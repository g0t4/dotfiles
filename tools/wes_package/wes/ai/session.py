"""Append-only session records and a separate, disposable model-input view."""

from __future__ import annotations

import json
import os
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from langchain_core.messages import SystemMessage, convert_to_messages


def timestamp():
    return datetime.now(UTC).isoformat()


def serialize_message(message):
    """Separate conversation content from local inference diagnostics."""
    finished_at = timestamp()
    roles = {"human": "user", "ai": "assistant", "system": "system", "tool": "tool"}
    body = {"role": roles[message.type], "content": deepcopy(message.content)}
    metadata = {}
    if message.type == "ai":
        body.update(deepcopy(message.additional_kwargs))
        # Preserve raw argument strings when available, rather than repeatedly
        # parsing/reformatting them. Malformed calls remain diagnostic metadata.
        raw_calls = body.pop("tool_calls", None)
        if message.tool_calls:
            valid_ids = {call["id"] for call in message.tool_calls}
            body["tool_calls"] = (
                [call for call in raw_calls if call.get("id") in valid_ids]
                if raw_calls
                else [
                    {
                        "id": call["id"],
                        "type": "function",
                        "function": {
                            "name": call["name"],
                            "arguments": json.dumps(call["args"]),
                        },
                    }
                    for call in message.tool_calls
                ]
            )
        metadata.update(
            response=deepcopy(message.response_metadata),
        )
        # FYI langchain usage is at message.usage_metadata, lets just copy it too even though it repeats openai usage format
        metadata["response"]["langchain_usage"] = deepcopy(message.usage_metadata)
        metadata["response"]["finished_at"] = finished_at
        if message.invalid_tool_calls:
            metadata["invalid_tool_calls"] = deepcopy(message.invalid_tool_calls)
        if raw_calls and message.invalid_tool_calls:
            metadata["raw_tool_calls"] = raw_calls
    if message.type == "tool":
        body["tool_call_id"] = message.tool_call_id
        if message.name:
            body["name"] = message.name
    if message.id:
        metadata["provider_message_id"] = message.id
    return body, metadata


def extract_usage(message):
    """Project the shared stats into the existing session counter names."""
    from langchain_openai_compatible import calculate_stats

    stats = calculate_stats(message)
    if stats.total_tokens is None:
        return None
    counts = {"total_tokens": stats.total_tokens, "prompt_tokens": stats.input.tokens,
              "completion_tokens": stats.output.tokens}
    return {key: value for key, value in counts.items() if value is not None}


def _create_trace_file(directory, local_start):
    """Use only enough of the local start time to distinguish this trace."""
    minute = local_start.strftime("%Y-%m-%d_%H%M")
    offset = f"{local_start.second * 1_000_000 + local_start.microsecond:07x}"
    # Most minutes need no suffix. Reveal timestamp precision from most to least
    # significant, so increasing timestamps retain their lexical order.
    candidates = [minute, *(f"{minute}_{offset[:width]}" for width in range(1, 8))]
    duplicate = 0
    while True:
        if candidates:
            stem = candidates.pop(0)
        else:
            # Identical microseconds can occur in different processes. A fixed
            # width counter handles these without replacing or renaming files.
            duplicate += 1
            stem = f"{minute}_{offset}_{duplicate:08x}"
        path = directory / f"{stem}.jsonl"
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        os.close(descriptor)
        return path


class Session:
    """One writer and one JSONL file for this Xonsh process's lifetime."""

    def __init__(self, directory, owner_ctx=None, *, trace_type="clanker_mode"):
        self.owner_ctx = owner_ctx
        self.trace_type = trace_type
        self.pid = os.getpid()
        self.id = uuid4().hex
        self.sequence = 0
        self.turn = 0
        self.messages = []
        # Latest reported provider token usage, for a live status line.
        self.token_usage = {}
        self._trace_tools = None
        self.active = False
        self.pending_prompt = ""
        self.saved_conversation_id = None
        self.saved_conversation_title = None
        directory = Path(directory).expanduser().resolve()
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = _create_trace_file(directory, datetime.now().astimezone())
        self.append("version", version=1)
        self.append(
            "session",
            session_id=self.id,
            trace_type=trace_type,
            pid=self.pid,
        )

    def replace_trace(self):
        """Delete an idle shell's current trace and continue logging to a fresh file."""
        if self.active:
            raise RuntimeError("Cannot replace a trace during an active turn")
        replacement = Session(self.path.parent, self.owner_ctx, trace_type=self.trace_type)
        try:
            if self._trace_tools is not None:
                replacement.record_tools(self._trace_tools)
            replacement.append("trace_rotation", after_turn_id=self.turn)
            self.path.unlink()
        except BaseException:
            replacement.path.unlink(missing_ok=True)
            raise
        self.id = replacement.id
        self.path = replacement.path
        self.sequence = replacement.sequence

    def record_tools(self, definitions):
        """Record the tool schema once per trace, then only when it changes."""
        if definitions != self._trace_tools:
            self.append("tools", tools=definitions)
            self._trace_tools = deepcopy(definitions)

    def append(self, kind, **fields):
        record = {
            "type": kind,
            "sequence": self.sequence,
            "timestamp": timestamp(),
            **fields,
        }
        # One flushed, newline-terminated record per append: tail -f consumers
        # can render it immediately. No previous bytes are read or rewritten.
        line = (
            json.dumps(record, ensure_ascii=False, default=str, separators=(",", ":"))
            + "\n"
        )
        with os.fdopen(os.open(self.path, os.O_WRONLY | os.O_APPEND), "w") as stream:
            stream.write(line)
        self.sequence += 1
        return record

    def record_round(self, source, round_index):
        """Store model diagnostics separately from the outbound conversation."""
        from langchain_openai_compatible import model_trace_fields

        return self.append("model_round", turn_id=self.turn, round=round_index + 1,
                           **model_trace_fields(source))

    def record_usage(self, message):
        """Record the latest reported model usage for the live status line.

        Providers report a per-response usage figure (input, output and
        total), so later reports replace earlier ones instead of summing.
        """
        usage = extract_usage(message)
        if usage is None:
            return
        for key, value in usage.items():
            self.token_usage[key] = value

    def usage_line(self):
        """Compact status text for the prompt toolbar, or None when unused."""
        total = self.token_usage.get("total_tokens")
        if total is None:
            return None
        return f"{total:,} tokens"

    def add_message(self, message, **local_metadata):
        body, metadata = serialize_message(message)
        metadata.update(local_metadata)
        record = self.append(
            "message", turn_id=self.turn, message=body, metadata=metadata
        )
        self.messages.append(record)

    def _outbound_body(self, record):
        body = deepcopy(record["message"])
        if not self.active or record["turn_id"] < self.turn:
            body.pop("reasoning_content", None)
        return body

    def outbound_bodies(self):
        return [self._outbound_body(record) for record in self.messages]

    def inherit_context(self, kind, records, **fields):
        """Make a restore or retry trace self-contained before the next turn."""
        boundary = self.append(kind, message_count=len(records), **fields)
        inherited = []
        for record in records:
            # Preserve turn semantics without attributing old inference stats
            # or duplicated provider payloads to this session.
            metadata = {key: record["metadata"][key] for key in
                        ("steering", "synthetic", "compaction", "automatic", "investigate")
                        if key in record["metadata"]}
            inherited.append(self.append(
                "message", turn_id=record["turn_id"], message=self._outbound_body(record),
                metadata={**metadata, "restored": True, "context_sequence": boundary["sequence"]},
            ))
        self.messages[:] = inherited

    def outbound(self):
        # Our event envelope and metadata never enter the inference request.
        return convert_to_messages(self.outbound_bodies())

    def clear(self):
        if self.active:
            raise RuntimeError("Cannot clear a conversation during an active turn")
        self.append("context_reset", after_turn_id=self.turn)
        self.messages.clear()
        self.saved_conversation_id = None
        self.saved_conversation_title = None

    def rollback_previous_turn(self):
        """Exclude the latest prior active turn from future model input.

        Trace records and external side effects are intentionally untouched. The
        system message is session context rather than part of the user-visible
        turn, so it remains active when the first turn is rolled back in-band.
        """
        ceiling = self.turn - 1 if self.active else self.turn
        candidates = {
            record["turn_id"]
            for record in self.messages
            if record["turn_id"] <= ceiling
            and record["message"]["role"] != "system"
        }
        if not candidates:
            raise RuntimeError("No prior conversation turn is available to roll back")
        rolled_back_turn_id = max(candidates)
        self.append(
            "context_rollback",
            rolled_back_turn_id=rolled_back_turn_id,
            during_turn_id=self.turn if self.active else None,
        )
        self.messages[:] = [
            record
            for record in self.messages
            if record["turn_id"] != rolled_back_turn_id
            or record["message"]["role"] == "system"
        ]
        return rolled_back_turn_id

    def has_conversation(self):
        return any(
            record["message"]["role"] != "system" or record["metadata"].get("compaction")
            for record in self.messages
        )

    def compact(self, summary):
        """Replace active inference context with system instructions plus summary."""
        if self.active:
            raise RuntimeError("Cannot compact a conversation during an active turn")
        if not summary.strip():
            raise RuntimeError("Compaction produced an empty summary")
        system = next(
            (
                record
                for record in self.messages
                if record["message"]["role"] == "system"
                and not record["metadata"].get("compaction")
            ),
            None,
        )
        if system is None:
            raise RuntimeError("No conversation is available to compact")
        before_count = len(self.messages)
        self.append(
            "context_compaction",
            before_message_count=before_count,
            after_turn_id=self.turn,
        )
        body, metadata = serialize_message(
            SystemMessage(f"Compacted prior conversation context:\n\n{summary.strip()}")
        )
        metadata.update(compaction=True, synthetic=True)
        compacted = self.append(
            "message", turn_id=self.turn, message=body, metadata=metadata
        )
        self.messages[:] = [system, compacted]
        return before_count


def get_session(xsh, directory):
    session = getattr(xsh, "_clanker_mode_session", None)
    if (
        session is None
        or session.owner_ctx is not xsh.ctx
        or session.pid != os.getpid()
    ):
        session = Session(directory, xsh.ctx)
        xsh._clanker_mode_session = session
    return session

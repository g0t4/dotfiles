# Clanker trace format, version 1

This is the reference for readers, formatters, and agents consuming Clanker
traces. No serializer knowledge is required. Traces are JSON Lines (`.jsonl`),
encoded as UTF-8: one JSON object per newline-terminated line. Embedded newlines
in values are escaped. Records are appended, never updated in place.

## File identity and naming

Each Xonsh process opens a main trace on first use and a separate trace for each retry. Its session ID is
inside the `session` record and is independent of its filename. Renaming a file
does not change its identity. Files are created exclusively with permissions
0600, and existing files are never overwritten to resolve a filename collision.

Filenames use the shell's local start time and grow only on collision:

```text
2026-11-12_1530.jsonl
2026-11-12_1530_1.jsonl
2026-11-12_1530_1b.jsonl
2026-11-12_1531.jsonl
```

The base is `YYYY-MM-DD_HHMM`. On collision, compute microseconds elapsed within
that minute (`second * 1_000_000 + microsecond`) as seven zero-padded lowercase
hex digits. Try its prefixes from one through seven digits, using the shortest
unused filename. The suffix is chronological timestamp precision, not a hash.
The `_` separator makes an unsuffixed filename sort before its suffixed siblings
under ordinary lexicographic ordering. Earlier filenames are never renamed.

If the entire seven-digit value also collides, append `_00000001`, incrementing
that eight-digit hexadecimal counter until exclusive creation succeeds. For
example: `2026-11-12_1530_1b5a4c0_00000001.jsonl`. This fallback handles multiple
processes with exactly the same microsecond start time. Denser clusters can have
longer names; most minutes need no suffix at all.

For increasing local start times, names sort chronologically even within a
minute. Local clock changes, daylight-saving fallback, or concurrent processes
scheduled out of timestamp order can affect that ordering. Use record timestamps
and session IDs for authoritative data; filenames are a human browsing aid.

For the shared viewer-compatible minimum, see the [Agent trace message format](../TRACE_FORMAT.md).

## Common envelope

Every record has:

| Field | Meaning |
| --- | --- |
| `type` | Record kind, listed below |
| `sequence` | Zero-based integer, increasing by one per record in this file |
| `timestamp` | ISO 8601 UTC event time, with timezone offset |

The first record is always `type: "version"` with `version: 1`. Its sequence is
zero. A reader should reject unsupported format versions rather than guessing.
Subsequent unknown record types or additional fields can be ignored safely by a
reader that does not need them. Physical line order and `sequence` are the event
order, even if the wall clock moves backward.

## Record types

| Type | Additional fields and meaning |
| --- | --- |
| `version` | `version`: integer format version, currently `1` |
| `session` | `session_id`: opaque string; `trace_type`: `"clanker_mode"`; `pid`: shell process ID |
| `tools` | `tools`: array of OpenAI tool definitions sent to the backend. Recorded before the first tool-bound request in a trace, then again only if definitions change. Applies to subsequent requests until the next `tools` record. |
| `turn_start` | `turn_id`: positive integer identifying one `clank` request. New records include the selected `profile` and `profile_settings` (configured model ID, reasoning effort, temperature, output-token limit, request timeout in seconds, and round limit). Null values mean discovery or provider defaults |
| `context_fork` | `source_trace`, `source_session`, and `source_turn` identify the original request. The branch inherits context from immediately before that request and records its own user message and subsequent events |
| `message` | `turn_id`, `message`: conversation body; `metadata`: local diagnostics |
| `error` | `turn_id`, `error`: object with exception `class` and string `message` |
| `turn_end` | `turn_id`, `status`: `"success"`, `"error"`, or `"interrupted"` |
| `trace_rotation` | `after_turn_id`: last local turn before deleting the current trace; subsequent events use the new file and earlier context remains in shell memory |
| `context_reset` | `after_turn_id`: last allocated turn ID, possibly `0` |
| `context_rollback` | `rolled_back_turn_id`: turn excluded from future model input; `during_turn_id`: active turn that requested it, or `null` for a manual idle rollback |
| `context_restore` | `conversation_id`, `title`, and `snapshot_version` identify a separately stored saved-context snapshot |
| `context_compaction` | `before_message_count` and `after_turn_id` mark replacement of active input by the following synthetic summary message |
| `context_investigation` | `turn_id`, `begin_sequence`, `result_sequence`, `kept` describe a completed investigation |

For `/investigate`, the user message has `metadata.investigate` and the opening
assistant tool call and response have `metadata.synthetic`. Model-initiated
investigations use ordinary tool messages. A premature answer can be followed
by a user-role message with `metadata.synthetic`, `metadata.steering` and
`metadata.investigation_reminder` set to true. This belongs to the same turn.
With `metadata.automatic` on the request, the first real tool request starts
the range and carries `metadata.investigating` so viewers can indent live work.
A temporary synthetic user notice has `metadata.automatic_notice`.
For `projection: "automatic"`, replace the inclusive range with the message
identified by `retained_sequences` and prepend `summary_prefix` to its text for
active context only. The prefix counts tool results and assistant rounds
(including the final answer) within this investigation. It points to the source
trace and inclusive sequence range, using record IDs rather than line numbers.
Use the recorded prefix
when replaying older traces. The original final reply remains unchanged on disk.
When `failed` is true the retained message is a synthetic recovery pointer.

For other projections on `context_investigation`, remove
the inclusive message range from the active view. When `kept` is true, retain
both original call/result pairs for `projection: "boundary_pairs"`. The findings
appear in the closing call arguments. Older records without `projection` retain
only the opening pair and replace its reply content with the content at
`result_sequence`. Without a closing event nothing changes.

Turn IDs increase across context resets. A normal turn starts with `turn_start`
and ends with `turn_end`. An error record precedes an unsuccessful turn ending.
A crash can leave a turn without its end event.

Context rollback is append-only context management. Earlier message records stay
in the trace, while the named turn is omitted from subsequent inference requests.
It does not represent or imply reversal of tool side effects. Replaying a trace
must apply reset and rollback records in sequence to reconstruct the active input
view.

A `context_restore` or `context_fork` with `message_count` precedes that many
ordinary message records containing the inherited active input, with fresh
local sequences, `metadata.restored` true and `metadata.context_sequence`
pointing to that event. Replace the active view with this block. Older events
without a count are links only. No prior inference stats are replayed.
Restore records include `after_turn_id`, the last
local turn before restore. Each restored non-steering user message starts a new
local turn from that point. Compaction keeps original records and appends a synthetic
system message with `metadata.compaction` and `metadata.synthetic` set to true.

### Message bodies

`message` contains conversation content, separate from trace-only metadata:

- `role`: `system`, `user`, `assistant`, or `tool`.
- `content`: text or provider-supported content blocks.
- Assistant tool calls use `tool_calls`: a list of objects with `id`,
  `type: "function"`, and `function: {name, arguments}`. `arguments` is a JSON
  **string**, not an object.
- Tool results carry `tool_call_id` matching the originating call, and an optional
  `name`. They are ordinary message records.
- Provider message extensions such as `reasoning_content` or `refusal` may appear.

`metadata` is entirely local and is never part of inference input:

| Field | Meaning |
| --- | --- |
| `response` | Assistant's provider response metadata; keys are provider-dependent |
| `response.finished_at` | UTC time when this message was recorded |
| `provider_message_id` | Optional provider-supplied message ID |
| `invalid_tool_calls` | Optional malformed-call diagnostics |
| `raw_tool_calls` | Original raw calls retained when malformed calls were present |
| `synthetic` | `true` for tool-result placeholders generated when a turn aborts |

Streaming previews are terminal-only. A completed model round writes one assistant
message after assembling its chunks, including trailing usage when supplied.
An interrupted stream follows the normal error and turn-end path.

There is no top-level response snapshot. Each assistant message retains its own
response and usage. Malformed calls are kept in diagnostics and excluded from
executable/replayed tool calls.

When supplied by the backend, `metadata.response` also preserves `metrics`
(including vLLM timing and speculative decoding statistics), `timings`, and
`sglext` verbatim. These diagnostics are not sent back as conversation content.

See the [chat viewer in ask-openai.nvim](https://github.com/g0t4/ask-openai.nvim/tree/master/tools/chat_viewer)
for more examples of the trace schema. Its
[`timings.py`](https://github.com/g0t4/ask-openai.nvim/blob/master/tools/chat_viewer/timings.py)
parses backend-specific timing and usage metrics.

### Context and outbound input

The system message is recorded on the first turn, then held unchanged. Follow-ups
append their messages and retain prior conversation. `context_reset` clears model
context without removing any trace records. The next turn records a fresh system
message. Reconstructing the active context also requires applying each investigation, rollback, restore,
and compaction in order. Restore links reference mutable snapshots, so a trace
alone cannot reconstruct an older version of an overwritten snapshot.

In compact display mode, `turn_start.progress_instruction` records the extra
instruction for this turn. Append two newlines and this string to the first
outbound system message for each round, or prepend it as a system message if
none leads the conversation. A missing or null value means no change. The
recorded system message stays unchanged. The shell tool description asks for a
leading `# Intent:` comment in compact mode. Tool parameters are unchanged.

Outbound input is constructed separately. Event envelopes and `metadata` are
never sent. `reasoning_content` from earlier turns is omitted from that input,
while remaining unchanged in the trace. The current LangChain provider also
omits reasoning on the wire within a turn. No automatic summarization or trimming
is applied. Local record timestamps do not affect the model prompt or its prefix.

If a turn aborts with pending tool calls, synthetic result messages close those
calls so the next user turn can be sent as a valid conversation. An interrupted
tool may already have changed shell state. Pending calls are not automatically
retried, and synthetic results must not be displayed as successful tool output.

## Live readers and durability

`clank --trace` prints the current trace path. A viewer can follow it with
`tail -n +1 -f /path/to/trace.jsonl`. Parse only newline-terminated records; buffer
an incomplete line until more bytes arrive. After a crash, an incomplete final
line can be ignored while earlier records remain readable.

Records are flushed to the OS after each append, not fsynced after each record.
The writer has one foreground owner per shell. This is a chronological event log,
not a branching graph or an automatic restart/resume format. The running process
keeps the current model context in memory. Existing legacy traces are not migrated.

### Model round traces

A `model_round` record contains `turn_id`, a one-based `round`, and a
`completion`. Each streamed inference attempt produces one record before
Clanker validates or executes any returned tool calls. Natural exhaustion
has outcome `completed`. Early close, Ctrl+C, or async cancellation has
outcome `cancelled`. A provider/consumer exception has outcome `error`.
A completed stream can still yield a turn error if its tool arguments or
finish reason fail validation. Partial responses are trace-only.

Read `completion` as an `AccumulatedCompletion` for completed streams or
an `InterruptedCompletion` otherwise. Both carry parsed backend events,
client wall times and per-event arrival offsets. New records also store a
`stats` snapshot alongside `completion`. Read `completion.stats` on either
validated trace to recalculate with the current client, including older records.
An interrupted attempt can have partial stats.
The existing `message` records remain the source for conversation replay.

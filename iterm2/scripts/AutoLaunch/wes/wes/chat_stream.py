import json
import os
import re
import time
from collections.abc import Awaitable, Callable

os.environ["TRANSFORMERS_NO_ADVISORY_WARNINGS"] = "1"
from langchain_core.language_models.chat_models import BaseChatModel

from langchain_openai_compatible import (
    AccumulatedCompletion, ChatOpenAICompatible, acapture_completion, model_trace_fields,
)
from services import Service, get_selected_service
from rare_alerts import slap_human
from logs import log

# Directory for iTerm2 streaming traces (mirrors nvim plugin's trace dir)
ASK_SHELL_TRACE_DIR = os.path.expanduser("~/.local/state/nvim/ask-openai/shell")
TIMEOUT_SECONDS = 15


def get_model() -> tuple[BaseChatModel, Service]:
    service = get_selected_service()
    log(f"using: {service}")

    if service.name == "anthropic":
        from langchain_anthropic import ChatAnthropic
        model = ChatAnthropic(
            model_name=service.model,
            api_key=service.api_key,
            timeout=TIMEOUT_SECONDS,
            stop=None,
        )
        return model, service

    model = ChatOpenAICompatible(
        stream_usage=True if service.name in {"ask_lan", "vllm"} else None,
        model=service.model,
        base_url=service.base_url,
        timeout=TIMEOUT_SECONDS,
        api_key=service.api_key, # optional, only if set
    )
    return model, service


async def ask_openai_async_type_response(
    messages: list[dict],
    on_chunk: Callable[[str], Awaitable[None]],
    clear_line: Callable[[], Awaitable[None]],
) -> None:
    """Stream OpenAI response and log trace after completion.

    Streaming chunks are sent via on_chunk as they arrive. After the stream
    completes, a trace file is written with session_id, messages, and full
    response metadata (token usage, timings, etc.).
    """
    await on_chunk("asking...")
    model, service = get_model()

    stream_kwargs = {}
    # service.max_tokens = 10 # testing
    if service.max_tokens is not None:
        stream_kwargs["max_tokens"] = service.max_tokens

    started_answer = False
    reasoning_chunks = 0
    async with acapture_completion(model.astream(messages, **stream_kwargs)) as stream:
        async for chunk in stream:
            try:
                if chunk.additional_kwargs.get("reasoning_content"):
                    if reasoning_chunks % 100 == 0:
                        await clear_line()
                        await on_chunk("thinking")
                    elif reasoning_chunks % 10 == 0:
                        await on_chunk(".")
                    reasoning_chunks += 1

                if chunk.text:
                    # Never submit a command while rendering the model's response.
                    text = chunk.text.replace("\n", " ").replace("\r", " ")
                    if text != chunk.text:
                        slap_human("newline in model response", "replacing with space, does it look ok?")
                    if not started_answer:
                        started_answer = True
                        text = re.sub(r'```', '', text).lstrip()
                        await clear_line()
                    await on_chunk(text)
                # Keep draining the stream for diagnostics after the finish reason.
                if chunk.response_metadata.get("finish_reason") == "length":
                    await on_chunk(f"# --- OOOPS I ran out off tokens, increase max_tokens {service.max_tokens=} --- ")
            except Exception as error:
                log(f"Error processing chunk: {error}")
                await on_chunk(f"Error processing chunk: {error}")
                return

    _save_iterm2_trace(messages, stream.get_final_completion(), service)


def _save_iterm2_trace(
    messages: list[dict], completion: AccumulatedCompletion, service: Service,
) -> None:
    """Write trace file after streaming completes.

    Mirrors the fish non-streaming trace format for consistency across
    both code paths (fish non-streaming and iTerm2 streaming).
    """
    try:
        os.makedirs(ASK_SHELL_TRACE_DIR, exist_ok=True)
    except OSError as e:
        log(f"Warning: could not create trace dir {ASK_SHELL_TRACE_DIR}: {e}")
        return

    message = completion.message
    response_data = dict(message.response_metadata)
    response_data.pop("headers", None)
    response_data.setdefault("model", service.model)
    response_data["service"] = service.name
    response_data.update(model_trace_fields(completion, include_completion=False))
    assistant_entry = {"role": "assistant", "content": message.text}
    if reason := response_data.get("finish_reason"):
        assistant_entry["finish_reason"] = reason
    if reasoning := message.additional_kwargs.get("reasoning_content"):
        assistant_entry["reasoning_content"] = reasoning
    trace_messages = [*messages, assistant_entry]

    unix_timestamp = int(time.time())

    trace_data: dict = {
        "session_id": unix_timestamp,
        "messages": trace_messages,
        "response": response_data,
    }
    if completion.raw_chunks:
        trace_data["last_sse"] = completion.raw_chunks[-1]

    trace_filename = f"{unix_timestamp}-trace.json"
    trace_path = os.path.join(ASK_SHELL_TRACE_DIR, trace_filename)

    try:
        with open(trace_path, "w", encoding="utf-8") as trace_file:
            json.dump(trace_data, trace_file, indent=2, ensure_ascii=False)
        log(f"# trace saved: {trace_path}")
    except OSError as e:
        log(f"Warning: could not write trace file {trace_path}: {e}")

# Agent trace message format

Use this format for JSON Lines traces that should open in
[`view_trace` from ask-openai.nvim](https://github.com/g0t4/ask-openai.nvim/tree/master/tools/chat_viewer).
The Neovim harness and Clanker already share this message envelope.

## Minimum record

Write one UTF-8 JSON object per line, in conversation order. The object is
the record. Put its kind in the top-level `type` field.

```jsonl
{"type":"message","message":{"role":"system","content":"Review the proposed edit."},"metadata":{}}
{"type":"message","message":{"role":"user","content":"Check the selected join."},"metadata":{}}
{"type":"message","message":{"role":"assistant","content":"","tool_calls":[{"id":"call_1","type":"function","function":{"name":"inspect","arguments":"{\"seconds\":16.2}"}}]},"metadata":{}}
{"type":"message","message":{"role":"tool","tool_call_id":"call_1","name":"inspect","content":"{\"active_at_cut\":true}"},"metadata":{}}
{"type":"message","message":{"role":"assistant","content":"This cut crosses active speech."},"metadata":{}}
```

- Set `type` to `"message"` for each message sent to or received from the agent.
  Use the nested `message` object for the OpenAI-compatible body. Write
  `metadata: {}` when there are no diagnostics.
- Use `system`, `user`, `assistant`, or `tool` as the role. Record the actual
  role used, including any synthetic messages the harness sends. An initial
  brief sent as a user message is a user record.
- Keep `content` as the original string, null, or ordered content-block array.
  Preserve image blocks and their data URLs when they are part of the model
  input. A filename or a summary alone cannot reproduce that input.
- Preserve assistant `tool_calls` with their original IDs and JSON argument
  **strings**. Tool replies are message records with the matching
  `tool_call_id`. The tool name is optional on the reply.
- Use `reasoning_content` for provider-returned reasoning when available.
  A writer may map an equivalent provider field to this viewer key.
- Append each history message once. A new request can reuse earlier messages
  without writing them again.
- The user-role fallback applies to **image attachments**. When a backend
  needs that fallback, send the text reply as `role: "tool"` with its
  `tool_call_id`, then send the image and its caption as a separate
  `role: "user"` message. Record both in the order sent. On the image record,
  `metadata.tool_call_id` links the image to the original call for display.
  Readers may also accept the older `metadata.tool_observation` key.

## Timing and optional records

Keep local diagnostics and provider statistics outside the message body.
`metadata.response` on assistant records is the shared location for
`model`, `finish_reason`, `finished_at`, `backend`, and provider `usage`,
`metrics`, or `timings` when available. Preserve provider units and keys.

For a non-streaming client, `metadata.response.client_timing` may contain
UTC ISO 8601 `started_at` and `ended_at`, plus monotonic `elapsed_ms`.
Report first-event, first-answer, or first-reasoning offsets only if measured.
Tool wall time can live in `metadata.tool_timing` with the same three fields.
Client observations and server-reported generation metrics describe different
intervals.

Additional top-level records are optional and each must have a `type`.
For example, `tools` can carry tool schemas, and `session`, `turn_start`,
`turn_end`, or `error` can describe the harness lifecycle. Optional top-level
`sequence` and `timestamp` fields make individual records easier to correlate.
Readers should use file order and skip record types they do not consume.

The [Clanker schema](clanker_mode/SCHEMA.md) shows a fuller implementation.
Its optional `model_round` records preserve streamed completions under
`completion`, including raw chunks and `completion.client_timing` with
per-event arrival offsets. The viewer can read the conversation from the
message records alone. No migration of older logs is required.

## Quick check

```sh
view_trace ./run.jsonl
view_trace --all --stats ./run.jsonl
```

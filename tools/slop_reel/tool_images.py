"""Encode tool results for the model's chat template."""


def tool_image_reply(model, call_id, text, images):
    if not images:
        return "tool", text
    # DeepSeek Vision drops tool image placeholders during prompt rendering.
    if "deepseek" in model.lower():
        return "user", [
            {"type": "text", "text": f"Tool result for {call_id}:\n{text}"},
            *images,
        ]
    return "tool", [{"type": "text", "text": text}, *images]

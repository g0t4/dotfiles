"""Encode tool results for the model's chat template."""


def tool_image_content(model, call_id, text, images):
    if not images:
        return text, []
    # DeepSeek Vision drops tool image placeholders during prompt rendering.
    if "deepseek" in model.lower():
        return text, [
            {"type": "text", "text": f"Media returned by tool call {call_id}."},
            *images,
        ]
    return [{"type": "text", "text": text}, *images], []

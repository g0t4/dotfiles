"""Build tool reply content with optional images."""


def tool_content(text, images):
    if not images:
        return text
    return [{"type": "text", "text": text}, *images]

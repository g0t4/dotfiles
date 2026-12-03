"""Discover and expand slash attachments in Clanker prompts."""

import re
from pathlib import Path


ATTACHMENT_NAME = re.compile(r"[\w-]+")
ATTACHMENT_TOKEN = re.compile(r"(?<!\S)/([\w-]+)(?!\S)")


def discover_attachments():
    global_skills = Path.home() / ".agents/skills"
    if not global_skills.is_dir():
        global_skills = Path.home() / "repos/github/g0t4/ask-openai.nvim/.agents/global/skills"

    cwd = Path.cwd()
    repo = next((path for path in (cwd, *cwd.parents) if (path / ".git").exists()), None)
    directories = [global_skills]
    if repo is not None:
        directories.append(repo / ".agents/local/skills")

    attachments = {}
    for directory in directories:
        for path in sorted(directory.glob("*/SKILL.md")):
            name = path.parent.name
            if ATTACHMENT_NAME.fullmatch(name) and path.is_file():
                attachments[name] = path
        for path in sorted(directory.glob("*.md")):
            name = path.stem
            if name.casefold() != "readme" and ATTACHMENT_NAME.fullmatch(name) and path.is_file():
                attachments[name] = path
    return attachments


def expand_attachments(prompt):
    if not ATTACHMENT_TOKEN.search(prompt):
        return prompt

    available = discover_attachments()
    attached = {}

    def attach(match):
        name = match[1]
        if name not in available:
            return match[0]
        if name not in attached:
            path = available[name]
            content = path.read_text(encoding="utf-8").strip()
            attached[name] = f"Skill /{name} ({path}):\n\n{content}"
        return ""

    request = ATTACHMENT_TOKEN.sub(attach, prompt)
    if not attached:
        return prompt
    return "\n\n".join(part for part in (request.strip(), *attached.values()) if part)

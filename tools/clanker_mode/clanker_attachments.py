"""Discover and expand slash attachments in Clanker prompts."""

import re
from pathlib import Path


ATTACHMENT_NAME = re.compile(r"[\w-]+")
ATTACHMENT_TOKEN = re.compile(r"(?<!\S)/([\w-]+)(?!\S)")


PROMPT_ATTACHMENTS = {"rag": "Attach semantic matches from the current repo"}


def repo_root():
    cwd = Path.cwd()
    return next((path for path in (cwd, *cwd.parents) if (path / ".git").exists()), None)


def discover_attachments():
    global_skills = Path.home() / ".agents/skills"
    if not global_skills.is_dir():
        global_skills = Path.home() / "repos/github/g0t4/ask-openai.nvim/.agents/global/skills"

    repo = repo_root()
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


def expand_attachments(prompt, *, on_error=None):
    if not ATTACHMENT_TOKEN.search(prompt):
        return prompt

    available = discover_attachments()
    attached = {}

    def attach(match):
        name = match[1]
        if name in PROMPT_ATTACHMENTS:
            attached.setdefault(name, None)
            return ""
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
    request = request.strip()
    if "rag" in attached:
        from clanker_retrieval import RetrievalError, indexed_repo, retrieve

        try:
            matches = retrieve(indexed_repo(), request, trace_source="clanker-rag")
        except RetrievalError as error:
            if on_error is not None:
                on_error(f"/rag unavailable: {error}")
        else:
            attached["rag"] = (
                "Semantic matches from the current repo "
                "(code excerpts for context):\n\n" + matches
            )
    return "\n\n".join(part for part in (request, *attached.values()) if part)

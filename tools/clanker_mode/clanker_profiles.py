"""Shell-local profile selection for Clanker's shared LangChain client."""

import os
import subprocess
from dataclasses import replace
from pathlib import Path
from tempfile import mkstemp


from wes.ai.profiles import (
    DEFAULT_PROFILE, DEEPSEEK, DEEPSEEK_LOW, DEEPSEEK_NONE, DEEPSEEK_PROFILES,
    INKLING, INKLING_LOW, OPENAI_MINI, Profile, PROFILES, QWEN4, QWEN4_HIGH, QWEN4_LOW,
    QWEN4_OFF, QWEN4_PROFILES, QWEN4_XHIGH,
)


def selected_profile(xsh, name=None):
    name = xsh.env.get("CLANKER_PROFILE", DEFAULT_PROFILE) if name is None else name
    if name not in PROFILES:
        raise ValueError(
            f"Unknown Clanker profile {name!r}. Choose from {', '.join(PROFILES)}"
        )
    return name


def preference_path(xsh):
    state = xsh.env.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(state) / "clanker_mode" / "profile"


def initialize_profile(xsh):
    try:
        saved = preference_path(xsh).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return
    if saved in PROFILES:
        xsh.env["CLANKER_PROFILE"] = saved


def switch_profile(xsh, name):
    name = selected_profile(xsh, name)
    path = preference_path(xsh)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = mkstemp(dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write((name + "\n").encode("utf-8"))
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    xsh.env["CLANKER_PROFILE"] = name


def resolve_profile(xsh, profile=None):
    """Resolve shell defaults once. An explicit Profile is ready to deploy as given."""
    if isinstance(profile, Profile):
        return profile
    name = selected_profile(xsh, profile)
    preset = PROFILES[name]
    if preset in DEEPSEEK_PROFILES:
        return replace(
            preset,
            base_url=xsh.env.get("CLANKER_BASE_URL", preset.base_url),
            model=xsh.env.get("CLANKER_MODEL", preset.model),
        )
    return preset


def get_model(xsh, name=None):
    from wes.ai.models import connect

    profile = resolve_profile(xsh, name)
    options = profile.client_options()
    if profile.api_key_env == "OPENAI_API_KEY":
        if profile.base_url != OPENAI_MINI.base_url:
            raise ValueError("OpenAI credentials require the OpenAI API endpoint")
        from langchain_openai import ChatOpenAI

        api_key = xsh.env.get("OPENAI_API_KEY") or _openai_keychain()
        # Reasoning with function tools requires Responses. Keep history in Clanker.
        options.update(client_class=ChatOpenAI, use_responses_api=True, store=False, output_version="v0")
    else:
        api_key = xsh.env.get(profile.api_key_env, "none") if profile.api_key_env else "none"
    return connect(
        profile.base_url,
        profile.model,
        api_key,
        "$CLANKER_MODEL",
        **options,
    )


def _openai_keychain():
    try:
        key = subprocess.check_output(
            ["/usr/bin/security", "find-generic-password", "-s", "openai", "-a", "ask", "-w"],
            text=True, stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        key = ""
    if not key:
        raise ValueError("Set OPENAI_API_KEY or add Keychain service openai, account ask")
    return key

"""Tests for the colorful command output transform (wes_colorful_output).

Unit tests exercise the pure function (wes_colorful_output.colorful_output)
alone. The e2e test execs the real rc.d/learn.xsh into a real xonsh shell and
drives the actual on_transform_command dispatch (pattern from
tools/clanker_mode/input_transform_test.py).
"""

import os
import sys
from pathlib import Path

import test_support  # noqa: F401  (puts lib dir on sys.path via WES_DOTFILES)

import pytest

from wes_colorful_output import colorful_output


# --- unit tests: the transform alone ---

@pytest.mark.parametrize(
    ("cmd", "expected"),
    [
        # docker compose
        ("docker compose ps", "grc docker compose ps"),
        ("docker compose ps -a", "grc docker compose ps -a"),
        ("docker compose ls", "grc docker compose ls"),
        ("docker compose ls -a", "grc docker compose ls -a"),
        # docker container / ps
        ("docker ps", "grc docker ps"),
        ("docker container ps", "grc docker container ps"),
        ("docker container ps -a", "grc docker container ps -a"),
        ("docker container ls", "grc docker container ls"),
        # docker images
        ("docker images", "grc docker images"),
        ("docker image ls", "grc docker image ls"),
        ("docker image ls --all", "grc docker image ls --all"),
        ("docker image list", "grc docker image list"),
        # docker volume / buildx / network
        ("docker volume ls", "grc docker volume ls"),
        ("docker volume list", "grc docker volume list"),
        ("docker buildx ls", "grc docker buildx ls"),
        ("docker buildx list", "grc docker buildx list"),
        ("docker network ls", "grc docker network ls"),
        # docker info / version
        ("docker info", "grc docker info"),
        ("docker system info", "grc docker system info"),
        ("docker version", "grc docker version"),
        # compose config -> highlight
        ("docker compose config", "docker compose config | highlight -l yaml"),
        # kubectl
        ("kubectl get pods -o yaml", "kubectl get pods -o yaml | highlight -l yaml"),
        ("kubectl get pods -o json", "kubectl get pods -o json | highlight -l json"),
        # hf / v1 models
        ("hf datasets info me/dset", "hf datasets info me/dset | highlight -l json"),
        ("curl https://x/v1/models", "curl https://x/v1/models | jq"),
    ],
)
def test_colorful_output_transforms(cmd, expected):
    assert colorful_output(cmd) == expected


@pytest.mark.parametrize(
    "cmd",
    [
        # already grc'd => no double prepend
        "grc docker compose ps",
        "grc docker images",
        # already highlighted => no second pipe
        "docker compose config | highlight -l yaml",
        "kubectl get pods -o yaml | highlight -l yaml",
        "curl https://x/v1/models | jq",
        # `command` opts out entirely
        "command docker compose ps",
        "command docker images",
    ],
)
def test_idempotent_and_opt_outs(cmd):
    assert colorful_output(cmd) is None


@pytest.mark.parametrize(
    "cmd",
    [
        # negatives: substring traps that must NOT be colored
        "docker logs info-foo-container",
        "docker logs -f info-foo-container",
        "docker buildx inspect",
        "docker compose info",
        "docker inspect mycontainer",
        "docker exec foo ps aux",
        "docker system df",
        "docker compose up -d",
        "docker compose down",
        "docker run -it alpine sh",
        "docker build -t me .",
        "docker rm info-foo-container",
        "docker stop info-foo-container",
        # non-docker commands
        "kubectl get pods",
        "kubectl edit deployment foo",
        "hf whoami",
        "git status",
        "echo docker images",  # first token is echo, not docker
        # blank / None
        "",
        "   ",
        None,
    ],
)
def test_colorful_output_negatives(cmd):
    assert colorful_output(cmd) is None


# --- e2e: real xonsh shell + real on_transform_command dispatch ---

@pytest.fixture
def shell():
    from xonsh.built_ins import XSH
    from xonsh.main import setup

    setup(
        shell_type="none",
        env={
            **os.environ,
            "XONSH_HISTORY_BACKEND": "dummy",
            "UPDATE_OS_ENVIRON": False,
        },
        ctx={},
    )
    yield XSH
    current_env = dict(os.environ)
    XSH.unload()
    os.environ.clear()
    os.environ.update(current_env)


def test_learn_xsh_registration_end_to_end(shell):
    from xonsh.events import events
    from xonsh.shell import transform_command

    root = Path(os.environ["WES_DOTFILES"])
    shell.ctx.update(
        XONSH_LIB=root / ".config/xonsh/lib", sys=sys, aliases=shell.aliases
    )
    source = (root / ".config/xonsh/rc.d/learn.xsh").read_text()
    shell.execer.exec(source, glbs=shell.ctx)

    # learn.xsh registers handlers on several events; discard them all afterwards
    registered = [
        (events.on_transform_command, ["implicit_cat", "wes_colorful_output"]),
        (events.on_command_not_found, ["wes_command_not_found"]),
        (events.on_postcommand, ["wes_habituate_new_commands_warnings"]),
    ]
    try:
        assert (
            transform_command("docker compose ps\n", show_diff=False)
            == "grc docker compose ps"
        )
        assert (
            transform_command("docker logs info-foo-container\n", show_diff=False)
            == "docker logs info-foo-container\n"  # untransformed keeps original trailing newline
        )
        assert (
            transform_command("docker compose up -d\n", show_diff=False)
            == "docker compose up -d\n"
        )
    finally:
        for event, names in registered:
            for name in names:
                handler = shell.ctx.get(name)
                if handler is not None:
                    event.discard(handler)

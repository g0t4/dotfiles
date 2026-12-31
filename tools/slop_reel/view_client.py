"""One-shot client for a running Slop Reel. Uses only the standard library."""

import argparse
import json
import os
import socket
import sys
from contextlib import suppress
from pathlib import Path


def connect(pid=None):
    directory = Path.home() / ".local/state/slop-reel"
    connections = {}
    for path in directory.glob("view-*.sock"):
        number = path.stem.removeprefix("view-")
        if not number.isdecimal() or (pid is not None and int(number) != pid):
            continue
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.settimeout(5)
        try:
            client.connect(str(path))
        except (FileNotFoundError, ConnectionRefusedError):
            client.close()
            continue  # A killed process may have left its socket behind.
        connections[number] = client
    if not connections:
        raise RuntimeError(
            "No running Slop Reel view API. Open a review or restart Slop Reel."
        )
    if len(connections) > 1:
        for client in connections.values():
            client.close()
        raise RuntimeError(
            "Several Slop Reel processes. Choose --pid from " + ", ".join(connections)
        )
    return next(iter(connections.values()))


def request_view(*, snapshot=False, full_ui=False, pid=None):
    """Return (state, PNG bytes). A state-only request returns empty bytes."""
    with connect(pid) as client, client.makefile("rb") as stream:
        if snapshot or full_ui:
            with suppress(OSError):
                client.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2**21)
        command = b"full-ui" if full_ui else b"snapshot" if snapshot else b"state"
        client.sendall(command + b"\n")
        state = json.loads(stream.readline())
        if "error" in state:
            raise RuntimeError(state["error"])
        image = stream.read(state["png_bytes"])
        if len(image) != state["png_bytes"]:
            raise RuntimeError("Incomplete Slop Reel snapshot")
        return state, image


def add_view_options(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--state", action="store_true", help="Print the current review as JSON"
    )
    group.add_argument(
        "--snapshot",
        type=Path,
        metavar="PNG",
        help="Save a new review image and print its JSON state",
    )
    group.add_argument(
        "--full-ui",
        type=Path,
        metavar="PNG",
        help="Include the Slop Reel controls, diagnostics and chat in a new image",
    )
    parser.add_argument("--pid", type=int, help="Select a running Slop Reel process")
    parser.epilog = "Inspect a running review\n  slop-reel --state\n  slop-reel --state | jq '.timeline.audio_selection'\n  slop-reel --snapshot /tmp/review.png\n  slop-reel --full-ui /tmp/review-ui.png"


def run(args):
    try:
        state, image = request_view(
            snapshot=bool(args.snapshot), full_ui=bool(args.full_ui), pid=args.pid
        )
        if args.snapshot or args.full_ui:
            path = (args.snapshot or args.full_ui).expanduser().absolute()
            with os.fdopen(
                os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
            ) as out:
                out.write(image)
            state["snapshot"] = str(path)
        print(json.dumps(state, ensure_ascii=False, indent=2))
        return 0
    except (OSError, RuntimeError, ValueError) as error:
        print(f"slop-reel: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    add_view_options(parser)
    args = parser.parse_args()
    if not (args.state or args.snapshot or args.full_ui):
        parser.error("Choose --state, --snapshot PNG or --full-ui PNG")
    sys.exit(run(args))

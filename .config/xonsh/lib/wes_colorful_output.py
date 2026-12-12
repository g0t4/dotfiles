"""Pure transform logic for colorful command output.

Extracted from `.config/xonsh/rc.d/learn.xsh` (which registers this as an
`on_transform_command` handler) so it can be unit tested without a shell.

cmd in -> cmd out (or None for "no changes")
"""

from xonsh.parsers.lexer import Lexer


def colorful_output(cmd: str):
    if cmd is None:
        return
    cmd = cmd.strip()  # strip trailing \n on submit
    tokens = Lexer().split(cmd)
    if not any(tokens):
        return

    first_token = tokens[0]

    if first_token == "command":
        # when I use `command` I am expressly requesting to not make changes to what I am running (i.e. my overrides for cat, or even these coloring of output)
        return

    if first_token == "docker":
        if "docker compose config" in cmd:
            if not "| highlight -l yaml" in cmd:
                return f"{cmd} | highlight -l yaml"
            return

        # these have grc configs (my custom ones in .grc/grc.conf + stock grc confs) so colorize with grc
        #   (same list as the `grc docker ...` aliases in zsh/universals/3-last/docker-specific.zsh)
        docker_subcommands_with_grc_configs = (
            "compose ps",
            "compose ls",
            "container ps",
            "container ls",
            "docker ps",  # plain `docker ps` (covered by stock conf.dockerps)
            "image ls",
            "image list",
            "images",
            "volume ls",
            "volume list",
            "buildx ls",
            "buildx list",
            "network ls",
            "docker info",  # explicit so we don't colorize `docker <subcommand> info` (b/c substring match!)
            "docker system info",  # my grc.conf maps `docker( system|) info` -> conf.dockerversion
            "version",
        )
        docker_subcommand_is_grc_configured = any(subcommand in cmd for subcommand in docker_subcommands_with_grc_configs)
        if docker_subcommand_is_grc_configured:
            if not cmd.startswith("grc "):
                return f"grc {cmd}"

    # PRN add commands from docker that I had setup with `grcify` that I removed in the fish configs too
    if first_token == "kubectl":
        if "-o yaml" in cmd:
            if not "| highlight -l yaml" in cmd:
                return f"{cmd} | highlight -l yaml"
        elif "-o json" in cmd:
            if not "| highlight -l json" in cmd:
                return f"{cmd} | highlight -l json"
        return  # nothing == no changes

    if cmd.startswith("hf datasets info"):
        if not "| highlight -l json" in cmd:
            return f"{cmd} | highlight -l json"

    if "/v1/models" in cmd:
        # this might upset me at some point, we shall see... endswith might work better
        if not "| jq" in cmd:
            return f"{cmd} | jq"

    # Interactive cat handles Markdown through our palette. Keep rendering
    # explicit (e.g. glow file.md), rather than appending another formatter.

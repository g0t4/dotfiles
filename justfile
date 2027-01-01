set default-list
set positional-arguments

# Run the root Python suite, optionally selecting paths or pytest flags
test *args:
    PYTHONPATH="$PWD/.config/xonsh/lib:$PWD/xonsh:$PWD" uv run --no-sync --with scipy python -m pytest "$@"

# Exercise Xonsh startup, completions and colocated library tests
test-xonsh *args:
    PYTHONPATH="$PWD/.config/xonsh/lib:$PWD/xonsh:$PWD" .venv/bin/python -m pytest tests/xonsh .config/xonsh/lib "$@"

# Test project discovery, invalidation and interactive expansion
test-abbrs:
    .venv/bin/python -m pytest -q .config/xonsh/lib/wes_project_abbreviations_test.py tests/xonsh/abbreviations_test.py tests/xonsh/local_config_test.py

# Sync the locked environment while keeping optional local tools
setup:
    uv sync --locked --inexact

# Update nix/mac flake lockfile and rebuild the installed profile (update -> commit -> upgrade)
nix-update *args:
    nix flake update --flake ./nix/mac "$@"
    git add nix/mac/flake.lock
    if ! git diff --cached --quiet; then git commit --author="Clanker Mode <wes.mcclure+clanker_mode@gmail.com>" -m "nix flake update (nix/mac)"; fi
    nix profile upgrade nix/mac

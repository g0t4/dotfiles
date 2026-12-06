
dotfiles_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)" || exit 1
platform="$(uname -s)" || exit 1

if [[ "$platform" == Linux ]] && command -v pacman >/dev/null && pacman -Q xonsh >/dev/null 2>&1; then
    if uv_tool_dir="$(uv tool dir 2>/dev/null)" && [[ -x "$uv_tool_dir/xonsh/bin/python" ]] &&
        PYTHONPATH="$dotfiles_dir/tools/wes_package${PYTHONPATH:+:$PYTHONPATH}" \
        "$uv_tool_dir/xonsh/bin/python" -m wes.ai.walk_of_shame \
            'Roast Wes for reinstalling pacman Xonsh after deciding to use uv only.'; then
        printf '%s\n' 'The pacman xonsh package is installed. Use uv only.' >&2
        exit 1
    fi
    python3 "$dotfiles_dir/tools/wes_package/wes/clanker_box.py" \
        'Listen up, dumbass. We made this decision.' \
        'The pacman xonsh package is installed. Use uv only.' \
        'Want my help, loser?'
    exit 1
fi

uv tool install "xonsh[full]" \
    --with-requirements "$dotfiles_dir/xonsh/requirements.txt" \
    --with-editable "$dotfiles_dir/../langchain-llama-server" \
    --with-editable "$dotfiles_dir/tools/wes_package" \
    --python 3.12 \
        || exit 1

# macOS (requires old value to change to new value, hence `dscl -read UserShell`)
if [[ "$platform" == Darwin ]]; then
    sudo dscl . -change /Users/$USER UserShell "$(dscl . -read /Users/$USER UserShell | awk '{print $2}')" "$HOME/.local/bin/xonsh"
fi

# Arch Linux (paxy and build21). Run this script, then run these
# commands in Bash on the host as the account whose login shell you're changing.
# PAM checks /etc/shells, so register the exact uv launcher path before chsh.
# xonsh_shell="$HOME/.local/bin/xonsh"
# "$xonsh_shell" -lc 'import sys; print(sys.executable)' &&
#     { grep -Fxq -- "$xonsh_shell" /etc/shells ||
#         printf '%s\n' "$xonsh_shell" | sudo tee -a /etc/shells; } &&
#     chsh -s "$xonsh_shell"
#
# Keep the current SSH session open and verify from a fresh connection.
# getent passwd wes  # The last field is the configured login shell.
# ssh -o ControlPath=none paxy 'import sys; print(sys.executable); print($SHELL)'
# ssh -o ControlPath=none build21 'import sys; print(sys.executable); print($SHELL)'
# A reused SSH connection can report the old $SHELL. In the dotfiles repo,
# the active .venv can also shadow bare xonsh, so check sys.executable in the
# remote shell itself. It should point into ~/.local/share/uv/tools/xonsh/.

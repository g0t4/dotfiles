
dotfiles_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)" || exit 1

uv tool install "xonsh[full]" \
    --with-requirements "$dotfiles_dir/xonsh/requirements.txt" \
    --with-editable "$dotfiles_dir/../langchain-llama-server" \
    --with-editable "$dotfiles_dir/tools/wes_package" \
    --python 3.12 \
        || exit 1

# stop using homebrew to install xonsh

# macos (requires old value to change to new value, hence `dscl -read UserShell`)
sudo dscl . -change /Users/$USER UserShell "$(dscl . -read /Users/$USER UserShell | awk '{print $2}')" "$HOME/.local/bin/xonsh"

# linux (todo)

# bypass `chsh` so you can use user installed xonsh and not need to modify /etc/shells to add it for every user
# sudo usermod -s "$HOME/.local/bin/xonsh" "$USER"
#
# FYI I am fine with xonsh via pacman for now... though it might be nice to use it via `uv` on linux machines too
# TODO migrate to uv tool install on linux machines?

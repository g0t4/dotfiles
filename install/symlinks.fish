#!/usr/bin/env fish

mkdir -p $HOME/.config

set -l dotfiles_dir $HOME/repos/github/g0t4/dotfiles
# start moving general symlinks to dotfiles here (consolidate them?)
ln -f -s $dotfiles_dir/.config/inputrc/.inputrc $HOME/.

# editline:
ln -f -s $dotfiles_dir/.config/editrc/.editrc $HOME/.

if string match --quiet Darwin (uname -s)
    # *** macOS

    # hammerspoon:
    mkdir -p $HOME/.hammerspoon
    ln -f -s $dotfiles_dir/.config/hammerspoon/init.lua $HOME/.hammerspoon/.
    ln -f -s $dotfiles_dir/.config/hammerspoon/config $HOME/.hammerspoon/. # DIR SYMLINK

    # PRN add ghostty for any linux envs?
    # ghostty
    mkdir -p $HOME/.config/ghostty
    ln -f -s $dotfiles_dir/.config/ghostty/config $HOME/.config/ghostty/.

    # *** iterm2 scripts dir
    if ! test -d $HOME/Library/Application\ Support/iTerm2/Scripts
        echo "MISSING $HOME/Library/Application\ Support/iTerm2/Scripts, do you have iTerm2 installed, not creating to avoid issues... create it and re-run this script"
    else
        # -n means don't follow target symlink (else recreates nested symlink)
        ln -f -n -s $dotfiles_dir/iterm2/scripts/ $HOME/Library/Application\ Support/iTerm2/Scripts
    end

end

# *** nvim ***
if command -q nvim
    mkdir -p $HOME/.config/nvim
    ln -f -s $dotfiles_dir/.config/nvim/init.lua $HOME/.config/nvim/init.lua
    mkdir -p $HOME/.config/nvim/colors
    ln -f -s $dotfiles_dir/.config/nvim/colors/wes.lua $HOME/.config/nvim/colors/wes.lua
    # FYI for directory symlinks, use only . on the end, else can end up with a symlink loop (nested symlink is created if exist already)
    ln -f -s $dotfiles_dir/.config/nvim/lua $HOME/.config/nvim/. # DIR SYMLINK
    ln -f -s $dotfiles_dir/.config/nvim/fnl $HOME/.config/nvim/. # DIR SYMLINK
    ln -f -s $dotfiles_dir/.config/nvim/queries $HOME/.config/nvim/. # DIR SYMLINK
    # ln -s $dotfiles_dir/.config/nvim/spell $HOME/.config/nvim/spell # PRN add this
    # ln -f -s $dotfiles_dir/.config/nvim/ftplugin $HOME/.config/nvim/. # DIR SYMLINK   # USE after/ftplugin
    ln -f -s $dotfiles_dir/.config/nvim/after $HOME/.config/nvim/. # DIR SYMLINK
    ln -f -s $dotfiles_dir/.config/nvim/coc-settings.json $HOME/.config/nvim/coc-settings.json
    ln -f -s $dotfiles_dir/.config/nvim/snippets $HOME/.config/nvim/. # DIR SYMLINK
    ln -f -s $dotfiles_dir/.config/nvim/UltiSnips $HOME/.config/nvim/. # DIR SYMLINK
end

#
# FYI no longer using vimrc, but I might want it back for some envs?
# $HOME/.vimrc

# *** tree-sitter
mkdir -p $HOME/.config/tree-sitter
ln -f -s $dotfiles_dir/.config/tree-sitter/config.json $HOME/.config/tree-sitter/config.json

# *** zed
if command -q zed
    mkdir -p $HOME/.config/zed
    ln -f -s $dotfiles_dir/.config/zed/settings.json $HOME/.config/zed/settings.json
end

# *** zellij
if command -q zellij
    mkdir -p $HOME/.config/zellij
    ln -f -s $dotfiles_dir/.config/zellij/config.kdl $HOME/.config/zellij/config.kdl
end

# *** bat (entire config dir now for config+syntaxes, can go back to one-off if this is problematic)
# FYI if not match then `/opt/homebrew/bin/trash -F $HOME/.config/bat`
ln -f -s $dotfiles_dir/.config/bat $HOME/.config/. # DIR SYMLINK
# bat cache --build # TODO

# *** fish
if ! test -d $HOME/.config/fish
    echo "MISSING $HOME/.config/fish, do you have fish installed, not creating to avoid issues... create it and re-run this script"
else
    ln -f -s $dotfiles_dir/fish/config/config.fish $HOME/.config/fish/.
end

# *** grc
ln -f -s $dotfiles_dir/.grc $HOME/. # DIR SYMLINK

# *** git ***
mkdir -p $HOME/.config/git
# PRN you could symlink all of ~/.config/git and not bother with specific items
ln -f -s $dotfiles_dir/.config/git/ignore $HOME/.config/git/.
ln -f -s $dotfiles_dir/.config/git/hooks $HOME/.config/git/. # DIR symlink
if string match --quiet Linux (uname -s)
    ln -f -s $dotfiles_dir/git/linux.gitconfig $HOME/.gitconfig
end
mkdir -p $HOME/bin
ln -s $dotfiles_dir/git/git-commit-with-function-context $HOME/bin/.
ln -s $dotfiles_dir/git/git-prune-unpushed-reflog $HOME/bin/.
ln -s $dotfiles_dir/git/git-tail $HOME/bin/.

# *** lesskey
ln -f -s $dotfiles_dir/.config/lesskey $HOME/.config/.

# *** hushlogin
touch $HOME/.hushlogin

if test -d $HOME/.ipython
    mkdir -p $HOME/.ipython/profile_default
    ln -f -s $dotfiles_dir/.ipython/profile_default/ipython_config.py $HOME/.ipython/profile_default/.
    ln -f -s $dotfiles_dir/.ipython/profile_default/ipython_kernel_config.py $HOME/.ipython/profile_default/.
end

# *** uv.toml
mkdir -p $HOME/.config/uv
ln -f -s $dotfiles_dir/.config/uv/uv.toml $HOME/.config/uv/.

# *** fd command
mkdir -p $HOME/.config/fd
ln -f -s $dotfiles_dir/.config/fd/ignore $HOME/.config/fd/.

# *** dust
mkdir -p $HOME/.config/dust
ln -f -s $dotfiles_dir/.config/dust/config.toml $HOME/.config/dust/.

# *** bash
ln -f -s $dotfiles_dir/bash/.bashrc $HOME/.bashrc
# I chose ~/.bash_profile b/c it wins over ~/.profile and ~/.bash_login
ln -f -s $dotfiles_dir/bash/.bash_profile $HOME/.bash_profile
ln -f -s $dotfiles_dir/bash/.bash_logout $HOME/.bash_logout

# *** ask-openai config
ln -f -s $dotfiles_dir/.config/ask-openai $HOME/.config/. # DIR symlink

# *** ~/.agents/skills
set -l ask_repo_path "$HOME/repos/github/g0t4/ask-openai.nvim"
if not test -d $ask_repo_path
    echo "Cloning ask-openai.nvim..."
    git clone --quiet https://github.com/g0t4/ask-openai.nvim $ask_repo_path
end
mkdir -p $HOME/.agents
ln -f -s $ask_repo_path/.agents/global/skills $HOME/.agents/. # DIR symlink (just skills for now) => should have skills dir from this repo as ~/.agents/skills and NOT ~/.agents/skills/skills

# * nix
mkdir -p $HOME/.config/nix
ln -f -s $dotfiles_dir/nix/nix.conf $HOME/.config/nix/nix.conf

# * xonsh
if test $HOME/.config/xonsh -ef $dotfiles_dir/.config/xonsh
    # already points where it should be
else
    echo "warning: $HOME/.config/xonsh points to "(readlink $HOME/.config/xonsh)" instead of $dotfiles_dir/xonsh - leaving it alone"
    echo "try `trash ~/.config/xonsh` and then re-run symlinks"
    return 1
end

ln -f -s $dotfiles_dir/.config/xonsh $HOME/.config/. # DIR SYMLINK

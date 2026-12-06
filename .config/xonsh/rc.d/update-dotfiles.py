from xonsh.built_ins import XSH

XSH.aliases["_update_dotfiles_et_al"] = [
    str(XONSH_LIB.resolve().parents[2] / "install" / "update_dotfiles_et_al.py")
]

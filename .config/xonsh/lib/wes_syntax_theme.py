"""Connect Rich source previews to the Wes palette."""
import os
import sys
from pathlib import Path

from rich.syntax import PygmentsSyntaxTheme

REPO_ROOT = Path(os.getenv("WES_DOTFILES"))
WES_PACKAGE_DIR = REPO_ROOT / "tools" / "wes_package"
sys.path.insert(0, str(WES_PACKAGE_DIR))

def syntax_theme():
    from wes.syntax import load_style

    # Read the palette for each preview so edits apply without restarting Xonsh.
    _, style = load_style()
    return PygmentsSyntaxTheme(style)

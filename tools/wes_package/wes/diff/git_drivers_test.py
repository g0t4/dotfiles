from pathlib import Path
import subprocess

import pytest

from wes.diff.side_by_side import render_side_by_side


ATTRIBUTES = Path(__file__).resolve().parents[4] / ".config/git/attributes"


@pytest.mark.parametrize(("suffix", "driver", "source", "heading"), [
    ("lua", "lua", "local function review()\n    before()\n    change()\n    after()\nend\n", "local function review()"),
    ("lua", "lua", "M.review = function()\n    before()\n    change()\n    after()\nend\n", "M.review = function()"),
    ("py", "python", "def review():\n    before()\n    change()\n    after()\n", "def review():"),
    ("md", "markdown", "# Review notes\n\nBefore.\nchange()\nAfter.\n", "# Review notes"),
    ("xsh", "xonsh", "@aliases.register\nasync def review():\n    before()\n    change()\n    after()\n", "async def review():"),
    ("xsh", "xonsh", "class Review:\n    before()\n    change()\n    after()\n", "class Review:"),
    ("yaml", "yaml", "review:\n  before: yes\n  changed: change()\n  after: yes\n", "review:"),
    ("yml", "yaml", "review:\n  before: yes\n  changed: change()\n  after: yes\n", "review:"),
])
def test_git_driver_labels_and_expands_context(tmp_path, suffix, driver, source, heading):
    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(tmp_path), "-c", f"core.attributesFile={ATTRIBUTES}", *args],
        )

    if driver in {"lua", "xonsh", "yaml"}:
        result = subprocess.run(
            ["git", "config", "--global", "--get", f"diff.{driver}.xfuncname"],
            capture_output=True, check=False,
        )
        if result.returncode == 1:
            pytest.skip(f"wes-bootstrap global diff.{driver}.xfuncname is not installed")
        result.check_returncode()

    git("init", "-q")
    path = tmp_path / f"sample.{suffix}"
    path.write_text(source)
    git("add", "--", path.name)
    path.write_text(source.replace("change()", "updated()"))
    assert git("check-attr", "diff", "--", path.name) == f"{path.name}: diff: {driver}\n".encode()

    patch = git("diff", "--no-color", "-U0", "--", path.name)
    rendered = render_side_by_side(patch, width=100, colored=False).decode()
    assert f"    @@ {heading}\n" in rendered

    expanded = git("diff", "--no-color", "-U0", "-W", "--", path.name)
    assert f" {heading}\n".encode() in expanded
    assert b"after" in expanded.lower() and b"after" not in patch.lower()

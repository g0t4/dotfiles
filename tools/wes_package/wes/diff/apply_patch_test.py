import re

from wes.diff.apply_patch import render_apply_patch


def test_apply_patch_preview_pairs_hunks_and_preserves_paths_and_anchors():
    patch = """*** Begin Patch
*** Update File: old path.py
*** Move to: new path.py
@@ def check():
 if active:
-    return count >= 2
+    return count > 2
@@
 display()
+finish()
*** End of File
*** Delete File: retired.py
*** End Patch
"""
    preview = render_apply_patch(patch, width=100)
    assert preview is not None
    assert re.search(rb"\x1b\[[\d;]*48;2;[\d;]+m>=\x1b", preview)
    plain = re.sub(rb"\x1b\[[\d;]*m", b"", preview).decode()
    assert "Renamed old path.py → new path.py" in plain and "Deleted retired.py" in plain
    assert "@@ def check():" in plain and plain.count("@@") == 2
    assert "*** End of File" in plain
    row = next(line for line in plain.splitlines() if "return count >= 2" in line)
    assert "return count > 2" in row and not re.search(r"│\s+\d+\s", row)


def test_apply_patch_preview_can_fall_back_for_unrecognized_input():
    patch = "*** Begin Patch\n*** Update File: app.py\n@@\nmalformed line\n*** End Patch\n"
    assert render_apply_patch(patch, width=100) is None

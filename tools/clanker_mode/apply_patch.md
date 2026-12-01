## Edit files with `apply_patch`

Here's a patch file to change the type of `win`:

*** Begin Patch
*** Update File: src/silence.py
@@
 @dataclass
 class DetectedSilence:
-    win: GapWindow
-    gap_rms: TimeSeries
-    analysis: AudioAnalysisResult
+    win: SilenceWindow
+    gap_rms: TimeSeries
+    analysis: AudioAnalysisResult
*** End Patch

In this case the ` @dataclass` and ` class GapContext:` are an anchor line for where to make the edit

*** Begin Patch
*** Add File: hello.txt
+Hello, world!
*** Update File: src/app.py
@@
 import sys
+from pathlib import Path
@@
 def greet():
-    print("Hello, world!")
+    print(Path("hello.txt").read_text().strip())
*** End Patch

## Format

Each file operation starts with a header:
*** Add File: <path>
*** Update File: <path>

Then one or more "hunks", each introduced by @@

Within a hunk each line must start with ("-" | "+" | " ")
- MINUS means remove the line
- PLUS means add the line
- SPACE means unchanged (an anchor line)

Include enough unchanged anchor lines to identify the change uniquely.

### Combining file operations

A patch can change multiple files:

### If a patch fails

- Inspect the current file before retrying.
- Check whitespace.
- Consdier splitting a large patch into smaller patches.

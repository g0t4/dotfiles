## Edit files with `apply_patch`

Change the type of `win`:

*** Begin Patch
*** Update File: src/silence.py
@@
 class DetectedSilence:
-    win: GapWindow
+    win: SilenceWindow
*** End Patch

The unchanged lines around `win` locate the edit.

Create a file:

*** Begin Patch
*** Add File: app.py
+import sys
+
+def greet():
+    print("Hello, world!")
+
+greet()
*** End Patch

Add a file and edit two parts of another:

*** Begin Patch
*** Add File: hello.txt
+Hello, world!
*** Update File: app.py
@@
 import sys
+from pathlib import Path
@@
 def greet():
-    print("Hello, world!")
+    print(Path("hello.txt").read_text().strip())
*** End Patch

## Hunks

Each hunk starts with a line containing only @@

Every line in a hunk starts with one character:
- "-" removes the line
- "+" adds the line
- " " (space) keeps the line unchanged and locates the edit

After that character, write the line exactly as it appears in the file, including
indentation.

Include enough unchanged lines to identify each change uniquely.

### If a patch fails

- Read the current file before retrying.
- Check whitespace and indentation.
- Split a large patch into smaller ones.

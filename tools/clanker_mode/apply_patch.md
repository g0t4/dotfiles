## Edit files with `apply_patch`

The patch uses this format:

*** Begin Patch
[ one or more file operations ]
*** End Patch

Each file operation starts with one of these headers:
*** Add File: <path>
*** Update File: <path>

Then one or more “hunks”, each introduced by @@ (optionally followed by a hunk header).

Within a hunk each line starts with:
+ for inserted text,
- for removed text, or
  space (" ") for context (unchanged lines to match)

At the end of a truncated hunk you can emit:
*** End of File

Include enough unchanged context to identify the change uniquely. Use an `@@`
function or class anchor when nearby lines alone are ambiguous.

### Patch grammar

Patch := Begin { FileOp } End
Begin := "*** Begin Patch" NEWLINE
End := "*** End Patch" NEWLINE
FileOp := AddFile | UpdateFile
AddFile := "*** Add File: " path NEWLINE { "+" line NEWLINE }
UpdateFile := "*** Update File: " path NEWLINE { Hunk }
Hunk := "@@" [ header ] NEWLINE { HunkLine } [ "*** End of File" NEWLINE ]
HunkLine := (" " | "-" | "+") text NEWLINE

### Combining file operations

A patch can coordinate changes across files, including adding or deleting files:

*** Begin Patch
*** Add File: hello.txt
+Hello world
*** Update File: src/app.py
@@ def greet():
-print("Hi")
+print("Hello, world!")
*** End Patch

### If a patch fails

- Inspect the current file before retrying.
- Check whitespace and surrounding context.
- Consdier splitting a large patch into smaller patches.

### Keeping patches focused

Here's a patch file to change the type of `win`:

```diff
*** Begin Patch
*** Update File: src/gap.py
@@ @dataclass
-class GapContext:
-    win: GapWindow
-    gap_rms: TimeSeries
-    analysis: AudioAnalysisResult
+class GapContext:
+    win: SilenceWindow
+    gap_rms: TimeSeries
+    analysis: AudioAnalysisResult
*** End Patch
```

This can be simplified to:

```diff
*** Begin Patch
*** Update File: src/gap.py
@@
-class GapContext:
-    win: GapWindow
+class GapContext:
+    win: SilenceWindow
*** End Patch
```

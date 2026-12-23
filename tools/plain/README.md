# plain

Strip ANSI escape sequences from a file (or stdin). Pure stdlib, no dependencies.

```sh
plain as                 # print file with escapes removed
cat as | plain           # read stdin when no file is given
plain < as               # same as above, redirect form
plain --strip-all < as   # also remove stray control chars + trailing whitespace
```

## Options

- `-v`, `--version` — print version and exit
- `-a`, `--strip-all` — also strip C0/C1 control characters and trailing whitespace
- `file` — omit to read stdin (anything else is treated as the file path)

By default the line structure of the input is preserved (only escape sequences
are removed), so the output is byte-for-byte the input minus sequences.

Exit codes: `0` success, `1` unreadable input file, `2` argument error
(from `argparse`).

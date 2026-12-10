# toml_query

Quickly pull values out of a TOML file using a jq-like dotted path.

```sh
toml_query project.scripts pyproject.toml
toml_query pyproject.toml project.scripts   # file first, path last
toml_query project.scripts keys pyproject.toml
toml_query project.dependencies pyproject.toml
toml_query project pyproject.toml
toml_query . pyproject.toml
cat pyproject.toml | toml_query project.scripts   # read from stdin
```

The path is dot-separated. Use `.` for the whole document. Tables render as
`key = value` lines (so `project.scripts` gives one line per script), arrays
and nested tables render indented across multiple lines so they're readable,
and scalars print bare. Pass `-c`/`--compact` to collapse tables and arrays
onto a single line instead (like `jq -c`):

```sh
toml_query project.dependencies pyproject.toml     # readable, multi-line
toml_query project.dependencies pyproject.toml -c  # one compact line
```

Both `toml_query <path> <file>` and `toml_query <file> <path>` work. A file
first lets you change the query path without ARROWING BACK over the filename.
Typing `tq` in Xonsh expands to `toml_query  pyproject.toml` with the cursor
ready between them, so you can immediately type a path like `project.scripts
keys` without arrowing over the filename. `tqc` does the same but adds `-c`
for compact single-line output.

A trailing `keys` operation lists a table's key names (jq-style):

```sh
toml_query project.scripts keys pyproject.toml   # one key per line
toml_query keys pyproject.toml                   # root table's keys
```

Key names come out sorted alphabetically, matching jq's `keys`.

A leading `.` marks the path as literal, so a table field literally named
`keys` is reachable with `.keys` instead of being treated as the `keys`
operation:

```sh
toml_query .keys config.toml   # reads the literal `keys` field
```

On a live terminal the output is colorized with `wes.syntax`'s TOML palette
(keys, operators, strings, and numbers each get the wes theme colors). Piped
output stays plain so other tools can consume it unchanged.

Powered by the stdlib `tomllib` (Python 3.11+). Xonsh registers `tq` as an
abbreviation for `toml_query`, and the `xompletions` system completes the
dotted path against the file on disk (deriving keys and offering the `keys`
operation).

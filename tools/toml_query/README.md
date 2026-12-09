# toml_query

Quickly pull values out of a TOML file using a jq-like dotted path.

```sh
toml_query project.scripts pyproject.toml
toml_query project.dependencies pyproject.toml
toml_query project pyproject.toml
toml_query . pyproject.toml
```

The path is dot-separated. Use `.` for the whole document. Tables render as
`key = value` lines (so `project.scripts` gives one line per script), arrays
render inline, and scalars print bare.

Powered by the stdlib `tomllib` (Python 3.11+). Xonsh registers `tq` as an
abbreviation for `toml_query`.

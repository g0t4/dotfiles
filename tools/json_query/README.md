# json_query

A jq-style query tool for JSON files. It uses a small, jq-like expression
language to pull values out of a document, prints readable multi-line JSON by
default, and supports tab-completion of the expression in Xonsh.

```sh
json_query .name package.json
json_query .dependencies | keys package.json   # object/array keys
json_query '.users[0].name' data.json
json_query '.users[] | .name' data.json        # iterate + project a field
json_query keys package.json                    # root table's keys
cat package.json | json_query .scripts          # read from stdin
json_query package.json .scripts                # flipped: file first, expr last
```

It reads JSONC-style JSON too: `//` line comments, `/* */` block comments, and
trailing commas in objects/arrays are stripped before parsing (unlike `jq`,
which requires strict JSON). Comment markers inside string literals like
`"http://..."` are preserved.

The expression is jq-style but simplified. Use `.` for the whole document,
`.key` (or bare `key`) for a field, `[index]` for array elements, `[start:end]`
for slices, and `[]` to iterate every array element (`.users[]`). The pipe
operator `|` feeds the stream into the next stage.

## Operators

A small set of unary operators transforms the current value. They may appear
as a trailing word after a path (`project keys`) or after a pipe
(`.deps | keys`):

| operator          | result                                          |
| ------------------ | ----------------------------------------------- |
| `keys`             | an object/array's key names (sorted)            |
| `values`           | an object's values in insertion order           |
| `length`           | number of elements, characters, or entries      |
| `type`             | `null`/`boolean`/`number`/`string`/`array`/`object` |
| `sort` / `reverse` | array ordering                                  |
| `unique`           | deduplicated array (stable)                     |
| `flatten`          | one-level array flattening                      |
| `to_entries`       | object → array of `{key, value}`                |
| `from_entries`     | array of `{key, value}` → object                |

Use a comma to emit several results from the same input, e.g.
`json_query '.scripts | keys, .deps | keys' package.json`.

Use `select(...)` to filter the stream to values matching a boolean condition,
e.g. `json_query '.users[] | select(.name == "alice") | .name' data.json`.
Conditions support `==`, `!=`, `<`, `>`, `<=`, `>=`, and `and`/`or`, along
with literal strings/numbers/booleans/null on either side.

## Output

Nested objects and arrays expand across indented lines by default so the
output is readable. Pass `-c`/`--compact` to render each value on a single
line (like `jq -c`), and `-r`/`--raw` to unquote top-level string scalars
(like `jq -r`):

```sh
json_query .users data.json        # readable, multi-line
json_query .users data.json -c     # one compact line
json_query -r .name data.json      # bare string, no quotes
```

Both `json_query <expr> <file>` and `json_query <file> <expr>` work. A file
first lets you edit the expression without ARROWING BACK over the filename.
The command is `json_query`; the `tq` abbreviation handles the TOML flavour,
and a handy `jq` alias isn't added so it doesn't shadow the real `jq`. Type
`json_query .` and Tab to see completions.

## Tab completion

In Xonsh, `json_query`'s expression argument completes against the JSON file
on disk. It derives object keys for the path you've typed, offers array
indices and `[]` iteration inside brackets, offers the `keys`/`length`/... 
operators, and understands `|` pipelines. Without an explicit file it falls
back to a discovered default (`package.json`, `tsconfig.json`, etc.) in the
current directory.

On a live terminal the output is colorized with `wes.syntax`'s JSON palette;
piped output stays plain for downstream tools.

Pure stdlib — no third-party dependencies. Xonsh registers `json_query` as a
completion provider via the `xompletions` system.

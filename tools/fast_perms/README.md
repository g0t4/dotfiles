# fast_perms: `fast_chown` / `fast_chmod`

Selectively fix ownership/permissions of a directory tree. `chown -R` /
`chmod -R` on big trees (e.g. `/opt/homebrew`) take minutes even when almost
nothing needs changing; these walk the tree with `fd`, stat each entry, and
touch **only** the entries that actually mismatch.

```
fast_chown user:group path   # recursively chown only mismatched entries
fast_chmod mode path         # recursively ADD missing mode bits, e.g. 'u+rw,g+rw'
```

Both are implicitly recursive: pass a directory and the whole tree is covered
(that is never what you don't want). A single file or symlink path is also
accepted.

## Contract / safety notes

- **Additive-only chmod**: `fast_chmod` ORs in the missing bits and never
  removes existing ones. Octal specs (`fast_chmod 755 .`) are deliberately
  rejected with exit code 2 — octal *sets* the mode and would remove bits.
- **Lazy sudo**: a plain `chown`/`chmod` runs first; sudo is only used for
  entries the current user can't touch (owned by someone else). Fixing your
  own files never prompts.
- **Symlinks**: `fast_chown` acts on the link itself (`chown -h`, via lstat
  for detection). `fast_chmod` skips symlinks entirely, because macOS/BSD
  `chmod` follows symlinks and would change the *target's* mode.
- **Directory traversal needs `g+x`**: `fast_chmod g+rw` on a `700` dir leaves
  group `rw-` (no execute) — other accounts then can't enter it at all. Dirs
  that were already `755` are fine (group has `rx`, `g+rw` just adds `w`).
  For a fresh share of a `700` dir use `fast_chmod g+rwx`. (Caveat: bits apply
  uniformly — `g+rx` also adds group-execute to regular files, harmless but
  noisy. And note `chown`/`chmod` both FOLLOW symlinks: use `chown -h` for
  the link itself.)
- **Blast radius**: like any chown/chmod, it does whatever you point it at.
  Use care on system trees (`/`, `/etc`, ...).
- **Requirement**: `fd` must be on PATH.

## Also available (module CLI)

```
python -m tools.fast_perms.fix_permissions assert-perms u+rw,g+rw /path
# asserts every entry has the bits; exits 1 (with a report) on any mismatch
```

## Install

```
uv tool install --editable .   # from the dotfiles repo root (re-run after adding tools)
```

Tests: `pytest tools/fast_perms/` (real tmp dirs/files; no root needed —
privilege escalation paths are covered with mocked subprocess).

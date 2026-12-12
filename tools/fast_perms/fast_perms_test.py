import subprocess
from pathlib import Path

import pytest

from tools.fast_perms import fix_permissions as fp


@pytest.fixture
def tree(tmp_path):
    """A small tree: regular files, a subdir, a hidden file, a symlink."""
    root = tmp_path / "tree"
    (root / "subdir").mkdir(parents=True)
    (root / "file_a.txt").write_text("a")
    (root / "subdir" / "file_b.txt").write_text("b")
    (root / ".hidden").write_text("h")
    (root / "link_to_a").symlink_to(root / "file_a.txt")
    return root


def all_entry_paths(tree):
    """What fd actually reports: files, hidden files, symlinks, and
    subdirectories (with trailing slash). The search root itself is NOT listed."""
    result = subprocess.run(
        ["fd", "--hidden", "--type", "f", "--type", "d", "--type", "l", ".", str(tree)],
        capture_output=True,
        text=True,
        check=True,
    )
    return sorted(result.stdout.splitlines())


def test_find_mismatches_returns_only_wrong_owner_or_group(tree):
    expected = all_entry_paths(tree)
    # mark everything as wrong except one file
    keep_right = str(tree / "file_a.txt")
    wrong = {path: ("root", "wheel") for path in expected if path != keep_right}

    def fake_stat(path):
        return wrong.get(str(path), ("wes", "admin"))

    mismatches = fp.find_mismatches(tree, "wes", "admin", stat_fn=fake_stat)

    assert sorted(mismatches) == sorted(wrong.keys())
    assert keep_right not in mismatches

    # group-only mismatch is also caught
    group_only = {path: ("wes", "staff") for path in expected if not path.endswith("/")}

    def fake_stat_group_only(path):
        return group_only.get(str(path), ("wes", "admin"))

    mismatches = fp.find_mismatches(tree, "wes", "admin", stat_fn=fake_stat_group_only)
    assert sorted(mismatches) == sorted(group_only.keys())


def test_fix_only_chowns_mismatches(tree):
    chown_calls = []

    def fake_stat(path):
        if path.endswith("file_b.txt"):
            return ("root", "wheel")
        return ("wes", "admin")

    fixed = fp.fix_permissions_recursively(
        "wes", "admin", tree, stat_fn=fake_stat, chown_runner=chown_calls.append, verbose=False
    )

    assert fixed == [str(tree / "subdir" / "file_b.txt")]
    assert chown_calls == [["wes:admin", str(tree / "subdir" / "file_b.txt")]]


def test_fix_no_mismatches_is_a_noop(tree):
    chown_calls = []

    fixed = fp.fix_permissions_recursively(
        "wes",
        "admin",
        tree,
        stat_fn=lambda path: ("wes", "admin"),
        chown_runner=chown_calls.append,
        verbose=False,
    )

    assert fixed == []
    assert chown_calls == []


def test_fix_covers_every_entry_when_all_mismatch(tree):
    chown_calls = []

    fixed = fp.fix_permissions_recursively(
        "wes", "admin", tree, stat_fn=lambda path: ("root", "wheel"), chown_runner=chown_calls.append, verbose=False
    )

    expected = [str(tree), *all_entry_paths(tree)]  # list_entries now includes the root
    assert sorted(fixed) == expected
    assert sorted(call[1] for call in chown_calls) == expected
    assert all(call[0] == "wes:admin" for call in chown_calls)
    # sanity: the tree really has hidden files, a subdir, and a symlink
    assert any(p.endswith("/.hidden") for p in expected)
    assert any(p.endswith("subdir/") for p in expected)
    assert any(p.endswith("link_to_a") for p in expected)


def test_empty_search_path_yields_root_only(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    # an empty dir still yields its own root entry (the root's perms matter)
    mismatches = fp.find_mismatches(empty, "wes", "admin", stat_fn=lambda path: ("wes", "admin"))
    assert mismatches == []
    assert fp.list_entries(empty) == [str(empty)]


def test_real_stat_matches_current_owner(tmp_path):
    # integration smoke test: real os.stat-based lookup on a real file
    import getpass
    import grp

    sample = tmp_path / "real.txt"
    sample.write_text("x")
    user, group = fp.owner_group_of(sample)
    assert user == getpass.getuser()
    assert group == grp.getgrgid(sample.stat().st_gid).gr_name


def test_parse_symbolic_modes():
    assert fp.parse_symbolic_modes("u+rw,g+rw") == [("u", 4), ("u", 2), ("g", 4), ("g", 2)]


def test_parse_symbolic_modes_rejects_garbage():
    with pytest.raises(ValueError):
        fp.parse_symbolic_modes("z+rw")
    with pytest.raises(ValueError):
        fp.parse_symbolic_modes("u+xyz")


class FakeStat:
    """lstat_fn stand-in: mode per path, default 0o644."""

    def __init__(self, modes=None, default=0o644):
        self.modes = modes or {}
        self.default = default

    def __call__(self, path):
        import types

        mode = self.modes.get(str(path), self.default)
        return types.SimpleNamespace(st_mode=mode)


def test_find_perms_mismatches_flags_missing_user_and_group_bits(tmp_path):
    tree = tmp_path / "tree"
    tree.mkdir()
    good_file = tree / "good.txt"
    good_file.write_text("g")
    good_file.chmod(0o664)  # u+rw g+rw ✓

    no_group_write = tree / "no_group_write.txt"
    no_group_write.write_text("n")
    no_group_write.chmod(0o644)  # missing g+w

    no_user_write = tree / "no_user_write.txt"
    no_user_write.write_text("n")
    no_user_write.chmod(0o444)  # missing u+w

    mismatches = fp.find_perms_mismatches(tree, "u+rw,g+rw")
    mismatch_paths = {path for path, _ in mismatches}

    assert str(good_file) not in mismatch_paths
    assert str(no_group_write) in mismatch_paths
    assert str(no_user_write) in mismatch_paths
    # reported mode is the real octal mode
    reported = dict(mismatches)
    assert reported[str(no_user_write)] == 0o444


def test_find_perms_mismatches_all_good_is_empty(tmp_path):
    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "a.txt").write_text("a")
    (tree / "a.txt").chmod(0o664)

    # inject modes via lstat_fn so this stays hermetic
    fake = FakeStat({str(tree / "a.txt"): 0o664}, default=0o664)
    assert fp.find_perms_mismatches(tree, "u+rw,g+rw", lstat_fn=fake) == []


def test_find_perms_mismatches_uses_injected_lstat(tmp_path):
    tree = tmp_path / "tree"
    tree.mkdir()
    entry = tree / "a.txt"
    entry.write_text("a")

    # the search root is scanned too now, so only mark the entry as bad
    fake = FakeStat({str(entry): 0o444}, default=0o664)
    mismatches = fp.find_perms_mismatches(tree, "u+rw,g+rw", lstat_fn=fake)
    assert [path for path, _ in mismatches] == [str(entry)]


# ---------------------------------------------------------------------------
# Integration tests: real files in real tmp dirs, real os.chmod/os.lstat
# ---------------------------------------------------------------------------


@pytest.fixture
def perm_tree(tmp_path):
    """Real tree with a range of modes; returns (root, paths dict)."""
    root = tmp_path / "tree"
    (root / "subdir").mkdir(parents=True)

    paths = {}

    def make(name, mode, content="x", subdir=False):
        path = (root / "subdir" / name) if subdir else (root / name)
        path.write_text(content)
        path.chmod(mode)
        paths[name] = path
        return path

    make("u_only.txt", 0o600)  # missing g+rw
    make("g_only.txt", 0o444)  # missing u+rw
    make("nothing.txt", 0o000)  # missing everything
    make("already.txt", 0o664)  # matches u+rw,g+rw exactly
    make("extra_bits.txt", 0o766)  # matches + has extra o+rw bits that must survive
    make("exec.txt", 0o500, subdir=True)  # executable, missing u+w and all g bits
    (root / "link").symlink_to(paths["already.txt"])  # symlink must be skipped
    return root, paths


def test_integration_chmod_fixes_every_missing_bit_and_preserves_extras(perm_tree):
    root, paths = perm_tree

    fixed = fp.apply_perms_fix(root, "u+rw,g+rw", verbose=False)

    fixed_set = {str(p) for p in fixed}
    assert fixed_set == {
        str(paths["u_only.txt"]),
        str(paths["g_only.txt"]),
        str(paths["nothing.txt"]),
        str(paths["exec.txt"]),
        str(root / "subdir") + "/",  # the dir itself (0o755) also lacks g+rw
        str(root),                   # the search root is included too (fd doesn't list it)
    }
    # every fixed entry now has all required bits
    for name in ("u_only.txt", "g_only.txt", "nothing.txt", "exec.txt"):
        mode = paths[name].stat().st_mode & 0o7777
        assert mode & 0o600 == 0o600, name  # u+rw
        assert mode & 0o060 == 0o060, name  # g+rw
    # pre-existing bits outside the spec are preserved
    assert (paths["exec.txt"].stat().st_mode & 0o7777) == 0o760  # was 0o500 (u r-x), +u+w +g+rw keeps u+x
    assert (paths["extra_bits.txt"].stat().st_mode & 0o7777) == 0o766  # untouched
    assert (paths["already.txt"].stat().st_mode & 0o7777) == 0o664  # untouched


def test_integration_chmod_skips_symlinks_and_does_not_touch_target(perm_tree):
    root, paths = perm_tree
    target_mode_before = paths["already.txt"].stat().st_mode

    fp.apply_perms_fix(root, "u+rw,g+rw", verbose=False)

    assert paths["already.txt"].stat().st_mode == target_mode_before
    # the symlink still points where it did
    assert (root / "link").is_symlink()
    assert (root / "link").resolve() == paths["already.txt"].resolve()


def test_integration_chmod_second_run_is_a_noop(perm_tree, capsys):
    root, _ = perm_tree

    first = fp.apply_perms_fix(root, "u+rw,g+rw", verbose=False)
    assert first  # something was fixed

    second = fp.apply_perms_fix(root, "u+rw,g+rw", verbose=True)
    assert second == []
    assert "nothing to do" in capsys.readouterr().out


def test_integration_chmod_accepts_a_single_file_path(tmp_path):
    target = tmp_path / "solo.txt"
    target.write_text("x")
    target.chmod(0o444)

    fixed = fp.apply_perms_fix(target, "u+w", verbose=False)

    assert fixed == [str(target)]
    assert target.stat().st_mode & 0o7777 == 0o644


def test_integration_chmod_spec_variants(tmp_path):
    # r-only spec on a file missing just the group read bit
    target = tmp_path / "r.txt"
    target.write_text("x")
    target.chmod(0o600)
    fp.apply_perms_fix(target, "g+r", verbose=False)
    assert target.stat().st_mode & 0o7777 == 0o640

    # x bit + 'o' who
    target.chmod(0o644)
    fp.apply_perms_fix(target, "o+x", verbose=False)
    assert target.stat().st_mode & 0o7777 == 0o645


def test_integration_chmod_cli_main(tmp_path, capsys):
    target = tmp_path / "cli.txt"
    target.write_text("x")
    target.chmod(0o644)

    fp.main(["chmod", "u+rw,g+rw", str(target), "--quiet"])
    assert target.stat().st_mode & 0o7777 == 0o664
    assert capsys.readouterr().out == ""  # --quiet suppresses output


def test_integration_chown_real_tree_owned_by_current_user_is_a_noop(tmp_path, capsys):
    # real files, real stat: everything already owned by the current user,
    # so expecting the current user:group must be a full no-op (no sudo!)
    import getpass
    import grp

    tree = tmp_path / "owned"
    tree.mkdir()
    (tree / "a.txt").write_text("a")
    (tree / "b").mkdir()
    (tree / "b" / "c.txt").write_text("c")

    current_user = getpass.getuser()
    current_group = grp.getgrgid((tree.stat().st_gid)).gr_name

    fixed = fp.fix_permissions_recursively(current_user, current_group, tree, verbose=True)
    assert fixed == []
    assert "nothing to do" in capsys.readouterr().out


def test_integration_chown_cli_main_noop_for_current_owner(tmp_path, capsys):
    import getpass

    tree = tmp_path / "owned2"
    tree.mkdir()
    (tree / "a.txt").write_text("a")

    current_user = getpass.getuser()
    current_group = fp.owner_group_of(tree)[1]
    fp.main(["chown", f"{current_user}:{current_group}", str(tree), "--quiet"])
    assert capsys.readouterr().out == ""


def test_chown_runner_escalates_to_sudo_on_failure(monkeypatch):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[0] == "chown":
            import subprocess

            raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(fp.subprocess, "run", fake_run)
    runner = fp.make_chown_runner(use_sudo_on_failure=True)
    runner(["wes:admin", "/some/path"])
    assert calls == [
        ["chown", "-h", "wes:admin", "/some/path"],
        ["sudo", "chown", "-h", "wes:admin", "/some/path"],
    ]


def test_chown_runner_without_sudo_escalation_reraises(monkeypatch):
    import subprocess

    def fake_run(cmd, **kwargs):
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(fp.subprocess, "run", fake_run)
    runner = fp.make_chown_runner(use_sudo_on_failure=False)
    with pytest.raises(subprocess.CalledProcessError):
        runner(["wes:admin", "/some/path"])


def test_chmod_runner_escalates_to_sudo_on_permission_error(monkeypatch):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)

    def fake_chmod(path, mode):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(fp.subprocess, "run", fake_run)
    monkeypatch.setattr(fp.os, "chmod", fake_chmod)
    runner = fp.make_chmod_runner(use_sudo_on_failure=True)
    runner("/some/path", 0o664)
    # plain octal digits: BSD chmod rejects the "0o" prefix
    assert calls == [["sudo", "chmod", "664", "/some/path"]]


def test_chmod_runner_without_sudo_escalation_reraises(monkeypatch):
    def fake_chmod(path, mode):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(fp.os, "chmod", fake_chmod)
    runner = fp.make_chmod_runner(use_sudo_on_failure=False)
    with pytest.raises(PermissionError):
        runner("/some/path", 0o664)


def test_apply_perms_fix_uses_injected_chmod_runner(tmp_path):
    target = tmp_path / "x.txt"
    target.write_text("x")
    target.chmod(0o644)

    calls = []
    fp.apply_perms_fix(
        target, "u+rw,g+rw", verbose=False, chmod_runner=lambda path, mode: calls.append((path, mode))
    )
    assert calls == [(str(target), 0o664)]
    # real mode untouched because the runner was fake
    assert target.stat().st_mode & 0o7777 == 0o644


def test_list_entries_accepts_single_symlink_path(tmp_path):
    # __share_to_wes passes the symlink itself (e.g. /Users/wes/.cache/uv)
    real = tmp_path / "real_dir"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)

    assert fp.list_entries(link) == [str(link)]


def test_owner_group_of_uses_lstat_for_symlinks(tmp_path):
    # the link's own owner (not the target's): both are the current user here,
    # but lstat is what `chown -h` acts on, so verify we go through lstat
    import getpass
    import grp

    real = tmp_path / "real.txt"
    real.write_text("x")
    link = tmp_path / "link"
    link.symlink_to(real)

    expected_group = grp.getgrgid(real.stat().st_gid).gr_name
    assert fp.owner_group_of(link) == (getpass.getuser(), expected_group)

    # and a broken symlink still resolves (lstat works on links w/o targets)
    broken = tmp_path / "broken"
    broken.symlink_to(tmp_path / "nonexistent")
    user, group = fp.owner_group_of(broken)
    assert user == getpass.getuser()


def test_parse_user_group_validates():
    assert fp.parse_user_group("wes:admin") == ("wes", "admin")
    for bad in ("wes", "wes:", ":admin", ""):
        with pytest.raises(ValueError):
            fp.parse_user_group(bad)


@pytest.mark.parametrize("octal_spec", ["755", "0755", "644", "0", "0644"])
def test_octal_mode_specs_rejected_with_clear_message(octal_spec):
    with pytest.raises(ValueError, match="octal mode specs are not supported"):
        fp.parse_symbolic_modes(octal_spec)
    # the message must steer toward the supported additive syntax
    with pytest.raises(ValueError, match="u\\+rw,g\\+rw"):
        fp.parse_symbolic_modes(octal_spec)


def test_octal_spec_via_cli_exits_2_with_message(tmp_path, capsys):
    target = tmp_path / "x.txt"
    target.write_text("x")

    with pytest.raises(SystemExit) as exit_info:
        fp.main(["chmod", "755", str(target)])
    assert exit_info.value.code == 2
    captured = capsys.readouterr()
    assert "octal mode specs are not supported" in captured.err
    # the file was NOT modified
    assert target.stat().st_mode & 0o7777 == 0o644


def test_bad_user_group_via_cli_exits_2_with_message(tmp_path, capsys):
    target = tmp_path / "x.txt"
    target.write_text("x")

    with pytest.raises(SystemExit) as exit_info:
        fp.main(["chown", "missing-colon", str(target)])
    assert exit_info.value.code == 2
    assert "expected user:group" in capsys.readouterr().err

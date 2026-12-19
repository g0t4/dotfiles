from rich.cells import cell_len

from .__main__ import build_parser, main
from .playground import variants


def test_shared_flags_and_variant_overrides():
    args = build_parser().parse_intermixed_args([
        "--playground", "--syntax", "--variant=--no-syntax --line-bg",
    ])
    (_, base), (_, other) = variants(args)
    assert base["syntax"] and not base["line_bg"]
    assert not other["syntax"] and other["line_bg"]
    assert base["word_diff"] and other["word_diff"]
    args.variant = ["base", "--dim-context", "--no-word-diff"]
    assert [opts["syntax"] for _, opts in variants(args)] == [True] * 3


def test_static_grid_shares_patch_and_fits_width(capsys):
    assert main(["--playground", "--syntax", "--replay", "line-contrast",
                 "--width", "180", "--color", "never"]) == 0
    output = capsys.readouterr().out
    assert output.count("log.debug") == output.count("send_receipt") == 4
    assert all(title in output for title in ("Baseline", "--line-bg", "--dim-context", "Both"))
    assert all(cell_len(row) <= 180 for row in output.splitlines())


def test_variant_is_display_only(capsys):
    assert main(["--playground", "--replay", "line-contrast", "--variant=--ref HEAD"]) == 2
    assert "unsupported --variant" in capsys.readouterr().err

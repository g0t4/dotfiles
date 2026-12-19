from diff_lesson import comparison, comparisons, example


def test_lesson_matches_the_edit_it_narrates():
    tiles = example()
    rows = {(tile["row"], tile["side"]): tile for tile in tiles}
    assert (1, 0) not in rows
    assert rows[1, 1]["text"].strip() == "log()"
    assert rows[2, 0]["number"] == 2 and rows[2, 1]["number"] == 3
    assert rows[2, 0]["patch"] == rows[2, 1]["patch"]
    assert rows[2, 0]["text"].strip() == "load()"
    assert [t["text"][a:b] for t in tiles for a, b in t["spans"]] == ["2", "5"]


def test_gits_choices_match_the_walkthrough():
    calls, letters, rn, split = comparisons()
    assert [run["pairs"] for run in calls["runs"]] == [[[2, 1], [3, 2]], [[1, 3]], [[1, 3]]]
    assert ["".join(letters["old"][a-1] for a, _ in run["pairs"])
            for run in letters["runs"]] == ["ACA", "ACD", "ABD"]
    myers, patience, histogram = rn["runs"]
    assert [46, 56] in myers["pairs"] and [46, 56] in patience["pairs"]
    assert [27, 43] in patience["pairs"] and [46, 37] in histogram["pairs"]
    assert all(run["aligned"] == [[i, i] for i in range(1, 60)] for run in rn["runs"])
    assert calls["same"] and letters["same"] and rn["same"]
    assert not split["same"]
    assert [run["hunks"] for run in split["runs"]] == [2, 1, 1]
    assert [[5, 4] in run["aligned"] for run in split["runs"]] == [False, True, True]
    six = comparison(["save()"] + ["tick()"] * 6, ["tick()"] * 6 + ["save()"])
    assert six["same"] and all(run["hunks"] == 1 for run in six["runs"])


def test_myers_reaches_the_goal_at_the_lcs_edit_cost():
    from diff_lesson import edit_waves

    waves = edit_waves("ABCDA", "ACABD")
    assert len(waves) - 1 == 5 + 5 - 2 * 3
    assert waves[0] == [[0, 0, 1, 1]]
    assert waves[-1][-1][2:] == [5, 5]
    assert edit_waves("AAA", "AAA") == [[[0, 0, 1, 1], [1, 1, 2, 2], [2, 2, 3, 3]]]


def test_source_view_keeps_syntax_and_marks_only_changed_words():
    from diff_lesson import source_view

    before = 'def color():\n    return "indigo"\n\n\ndef icon():\n    return "apple"'
    after = before.replace('indigo', 'mint').replace('apple', 'worm')
    lines = source_view(before, after)
    assert [line["changes"] for line in lines] == [[], [[12, 16]], [], [], [], [[12, 16]]]
    keyword, name = lines[0]["tokens"][:2]
    assert (keyword["text"], name["text"], name["column"]) == ("def", "color", 4)
    assert keyword["rgb"] != name["rgb"]
    assert all(not line["changes"] for line in source_view(before, before))

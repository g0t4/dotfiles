from diff_lesson import example


def test_lesson_matches_the_edit_it_narrates():
    tiles = example()
    rows = {(tile["row"], tile["side"]): tile for tile in tiles}
    assert (1, 0) not in rows
    assert rows[1, 1]["text"].strip() == "log()"
    assert rows[2, 0]["number"] == 2 and rows[2, 1]["number"] == 3
    assert rows[2, 0]["patch"] == rows[2, 1]["patch"]
    assert rows[2, 0]["text"].strip() == "load()"
    assert [t["text"][a:b] for t in tiles for a, b in t["spans"]] == ["2", "5"]

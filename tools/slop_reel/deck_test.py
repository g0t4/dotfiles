"""Round-trip the Stream Deck layouts without starting the desktop application."""

import json

import pytest
from PIL import Image
from wes.streamdeck import profile

from deck import populate


@pytest.mark.parametrize(
    "device, count", [("1XL", 18), ("2XL", 18), ("3XL", 32), ("4+", 8)]
)
def test_layout(tmp_path, monkeypatch, device, count):
    monkeypatch.setenv("STREAMDECK_PROFILES_DIR", str(tmp_path))
    bundle = tmp_path / "test.sdProfile"
    page = bundle / "Profiles" / "TEST"
    page.mkdir(parents=True)
    (bundle / "manifest.json").write_text(
        json.dumps({"Name": "Review", "Pages": {"Current": "test"}})
    )
    controllers = ["Keypad"] if device != "4+" else ["Encoder", "Keypad"]
    (page / "manifest.json").write_text(
        json.dumps({"Controllers": [{"Type": c, "Actions": None} for c in controllers]})
    )
    p = profile("Review")
    monkeypatch.setattr("deck.face", lambda *_: Image.new("RGB", (1, 1)))
    populate(p.current_page, device)
    keys = list(p.buttons(controller="Keypad"))
    assert len(keys) == count
    if device == "1XL":
        reopen = next(b for b in keys if b.pos == "6,0")
        assert reopen.data["States"][0]["Title"] == "Reopen Last"
        chord = reopen.settings["Hotkeys"][0]
        assert (chord["VKeyCode"], chord["KeyModifiers"]) == (17, 9)
        close = next(b for b in keys if b.pos == "7,0")
        assert close.data["States"][0]["Title"] == "Close Others"
        chord = close.settings["Hotkeys"][0]
        assert (chord["VKeyCode"], chord["KeyModifiers"]) == (44, 15)
    for b in keys:
        col, row = map(int, b.pos.split(","))
        assert 0 <= col < (4 if device == "4+" else 8)
        assert 0 <= row < (2 if device == "4+" else 4)
        assert (page / b.data["States"][0]["Image"]).is_file()
    if device == "4+":
        assert [
            [slot["VKeyCode"] for slot in b.settings["Hotkeys"]]
            for b in p.buttons(controller="Encoder")
        ] == [[0, 2, 35, -1], [38, 37, 32, -1], [123, 124, 49, -1], [27, 24, 29, -1]]
    with pytest.raises(ValueError, match="not blank"):
        populate(p.current_page, device)

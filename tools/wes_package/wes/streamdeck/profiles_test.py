import json

import pytest

from .profiles import clone_action, create_profile, profile
from .hotkeys import hotkey


@pytest.fixture
def template(tmp_path, monkeypatch):
    monkeypatch.setenv("STREAMDECK_PROFILES_DIR", str(tmp_path))
    bundle = tmp_path / "test.sdProfile"
    page = bundle / "Profiles" / "ONE"
    page.mkdir(parents=True)
    (bundle / "manifest.json").write_text(
        json.dumps(
            {
                "Name": "Default",
                "Device": {"UUID": "test"},
                "Version": "3.0",
                "Pages": {"Current": "one"},
            }
        )
    )
    (page / "manifest.json").write_text(
        json.dumps(
            {
                "Controllers": [
                    {"Type": "Encoder", "Actions": None},
                    {"Type": "Keypad", "Actions": None},
                ]
            }
        )
    )
    return profile("Default")


def test_same_position_and_blank_controllers(template):
    page = template.current_page
    page.set_button("0,0", hotkey("Cmd+Left"))
    page.set_button("0,0", hotkey("P", left="A", right="D"), controller="Encoder")
    page.save()
    page = template.current_page
    key, dial = (
        list(page.buttons(controller="Keypad"))[0],
        page.find(controller="Encoder")[0],
    )
    assert key.settings["Hotkeys"][0]["KeyModifiers"] == 8
    assert [h["VKeyCode"] for h in dial.settings["Hotkeys"]] == [0, 2, 35, -1]
    page.remove_button("0,0", controller="Encoder")
    assert list(page.buttons()) == [key]
    with pytest.raises(KeyError):
        page.set_button("0,0", {}, controller="unknown")


def test_nested_actions_and_clone(template):
    page = template.current_page
    parent = hotkey("A")
    parent["Actions"] = [{"Actions": [hotkey("B", title="inside")]}, hotkey("C")]
    page.set_button("1,0", parent)
    assert len(list(page.buttons())) == 1
    assert page.find(title="inside", recursive=True)[0].child_path == (0, 0)
    other = clone_action(parent)
    assert other["Actions"][1]["ActionID"] != parent["Actions"][1]["ActionID"]
    other["States"][0]["Title"] = "changed"
    assert parent["States"][0]["Title"] == ""


def test_blank_smart_profile(template):
    create_profile("Reel", like=template, app="/Reel.app")
    p = profile("Reel", device="test")
    assert p.app == "/Reel.app" and len(p.layouts) == 2
    assert not list(p.buttons())
    assert [c["Type"] for c in p.current_page.controllers] == ["Encoder", "Keypad"]
    with pytest.raises(FileExistsError):
        create_profile("Duplicate", like=template, app="/Reel.app")
    p.set_app("/New.app")
    assert profile("Reel").app == "/New.app"

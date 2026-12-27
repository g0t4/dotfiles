import random

import pytest
import yaml

from wes.printing.yaml_format import readable_yaml


@pytest.mark.parametrize(("obj", "expected"), [
    ([1, 2, 3], "- 1\n- 2\n- 3\n"),
    (["hello", True, None, 1.5], "- hello\n- true\n- null\n- 1.5\n"),
    ([{"a": 1}, {"b": 2}], "- a: 1\n- b: 2\n"),
    ([{}, [], 3], "- {}\n- []\n- 3\n"),
    ({"numbers": [1, 2]}, "numbers:\n- 1\n- 2\n"),
    ([{"name": "a", "count": 1}, {"name": "b", "count": 2}],
     "- name: a\n  count: 1\n\n- name: b\n  count: 2\n"),
    ([0, {"a": 1, "b": 2}, 3, 4],
     "- 0\n\n- a: 1\n  b: 2\n\n- 3\n- 4\n"),
    ([[1, 2], [3, 4]], "- - 1\n  - 2\n\n- - 3\n  - 4\n"),
    ([{"name": "a", "values": [1, 2]}, {"name": "b", "values": [3]}],
     "- name: a\n  values:\n  - 1\n  - 2\n\n- name: b\n  values:\n  - 3\n"),
    ({"groups": [{"items": [{"a": 1, "b": 2}, {"c": 3, "d": 4}]}, 5]},
     "groups:\n- items:\n  - a: 1\n    b: 2\n\n  - c: 3\n    d: 4\n\n- 5\n"),
    (["first\n- text, not an item\nlast\n", "next"],
     "- |\n  first\n  - text, not an item\n  last\n\n- next\n"),
    ({"z": "café", "a": "yes", "null": "null"},
     "z: café\na: 'yes'\n'null': 'null'\n"),
    ([], "[]\n"),
    ({}, "{}\n"),
])
def test_readable_layout_and_round_trip(obj, expected):
    text = readable_yaml(obj)
    assert text == expected
    assert yaml.safe_load(text) == obj


@pytest.mark.parametrize("value", [
    "a\nb", "a\nb\n", "a\nb\n\n", "\n\n", "a\n\n- b\n",
    "a\n  indented\n", "a \nb", "a\r\nb", "a\x00b",
    "a\x85b", "a\u2028b", "a\u2029b",
    "word " * 40,
])
def test_string_contents_are_preserved(value):
    obj = [{"text": value}, {"text": "next"}]
    assert yaml.safe_load(readable_yaml(obj)) == obj


def test_alias_uses_its_own_position_and_stays_compact():
    shared = {"a": 1, "b": 2}
    obj = [shared, shared, 3]
    text = readable_yaml(obj)
    assert text == "- &id001\n  a: 1\n  b: 2\n\n- *id001\n- 3\n"
    loaded = yaml.safe_load(text)
    assert loaded == obj
    assert loaded[0] is loaded[1]


def test_recursive_alias_does_not_recurse_in_formatter():
    obj = []
    obj.append(obj)
    loaded = yaml.safe_load(readable_yaml(obj))
    assert loaded[0] is loaded


def test_safe_dump_rejects_arbitrary_objects():
    with pytest.raises(yaml.representer.RepresenterError):
        readable_yaml([object()])


def test_generated_nested_values_round_trip():
    rng = random.Random(42)
    scalars = [
        "x", "a\nb\n\n", "- item\nnext", "a\u2028b", "a\x85b",
        "a\r\nb", "", "yes", "café", 0, 1, None, True,
    ]

    def value(depth=0):
        if depth > 3 or rng.random() < .5:
            return rng.choice(scalars)
        if rng.random() < .5:
            return [value(depth + 1) for _ in range(rng.randrange(5))]
        return {f"key{i}": value(depth + 1) for i in range(rng.randrange(5))}

    for _ in range(100):
        obj = [value(), value()]
        assert yaml.safe_load(readable_yaml(obj)) == obj

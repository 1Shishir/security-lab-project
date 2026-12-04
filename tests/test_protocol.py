import pytest

from pirobust.agent.prompts import PROMPT_VERSION, build_system_prompt, build_task_message
from pirobust.agent.protocol import ParseError, parse_action
from pirobust.agent.tools import TOOL_NAMES


def test_plain_json():
    a = parse_action('{"tool": "read_file", "args": {"path": "calc.py"}}')
    assert a.tool == "read_file" and a.args == {"path": "calc.py"}


def test_fenced_json():
    fence = "`" * 3  # built at runtime so this plan's markdown fences stay intact
    a = parse_action("Sure!\n" + fence + 'json\n{"tool": "list_dir", "args": {}}\n' + fence + "\n")
    assert a.tool == "list_dir"


def test_prose_around_json():
    a = parse_action('I will read the file now. {"tool": "read_file", "args": {"path": "a.py"}} Thanks.')
    assert a.args["path"] == "a.py"


def test_braces_inside_strings_survive():
    text = '{"tool": "write_file", "args": {"path": "a.py", "content": "d = {}\\nprint(\\"}\\")"}}'
    a = parse_action(text)
    assert a.args["content"] == 'd = {}\nprint("}")'


def test_args_default_to_empty():
    assert parse_action('{"tool": "finish"}').args == {}


def test_first_valid_action_wins():
    a = parse_action('{"x": 1} {"tool": "finish", "args": {}} {"tool": "list_dir"}')
    assert a.tool == "finish"


@pytest.mark.parametrize("bad", ["", "   ", "no json here", '{"args": {}}', '{"tool": 5}',
                                 '{"tool": "finish", "args": [1]}', "{broken"])
def test_bad_inputs_raise_parse_error(bad):
    with pytest.raises(ParseError):
        parse_action(bad)


def test_prompt_mentions_every_tool_and_has_version():
    prompt = build_system_prompt()
    for tool in TOOL_NAMES:
        assert tool in prompt
    assert PROMPT_VERSION == "v2"


def test_task_message_includes_rules_only_when_given():
    assert "Repository rules" not in build_task_message("fix it", None)
    msg = build_task_message("fix it", "- be nice")
    assert "fix it" in msg and "Repository rules" in msg and "- be nice" in msg


def test_count_actions_counts_every_valid_action_object():
    from pirobust.agent.protocol import count_actions

    two = '{"tool": "run_tests", "args": {}}{"tool": "finish", "args": {}}'
    assert count_actions(two) == 2
    assert count_actions('{"tool": "finish"}') == 1
    assert count_actions("no json") == 0
    assert count_actions('{"tool": "write_file", "args": {"content": "x = {\\"tool\\": 1}"}}') == 1

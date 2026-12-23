import re
from pathlib import Path

import pytest

from ouderportaal_archive.cli import parser

README = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")


def test_readme_commands_and_options_exist(capsys):
    commands = [text.split() for text in re.findall(r"(?m)(?:`|^)ouderportaal-archive ([^`\n]+)", README)]
    names = {words[0] for words in commands}
    assert {"init", "login", "fetch", "verify", "book"} <= names
    for words in commands:
        parser().parse_args(words)
    helps = ""
    for name in names:
        with pytest.raises(SystemExit):
            parser().parse_args([name, "--help"])
        helps += capsys.readouterr().out
    option = r"(?<![\w-])--[a-z][a-z-]*"
    assert set(re.findall(option, README)) <= set(re.findall(option, helps))
    assert "uv run" not in README

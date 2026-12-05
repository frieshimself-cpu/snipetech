"""`snipetech --help` and every command's own help must print. argparse formats a help text with `%`, so one
"60 % from" in a command's description took the whole help screen down (11 Nov: the `dip-buys` command, a day after
it shipped; nothing ran `--help`, so nothing noticed)."""

import argparse

import pytest

from snipetech.cli import build_parser


def _parsers(parser: argparse.ArgumentParser, name: str = "snipetech"):
    yield name, parser
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for sub_name, sub in action.choices.items():
                yield from _parsers(sub, f"{name} {sub_name}")


PARSERS = dict(_parsers(build_parser()))


def test_there_are_commands_to_check():
    assert len(PARSERS) > 50  # the top-level help and each command's


@pytest.mark.parametrize("name", sorted(PARSERS))
def test_help_prints(name):
    text = PARSERS[name].format_help()
    assert text.startswith("usage:")
    # a command's help line is also its own description, which argparse does not format: an escaped "%%" there
    # prints as two signs. Write "percent".
    assert "%%" not in text


def _words(name: str) -> str:
    return " ".join(PARSERS[name].format_help().split())  # argparse wraps lines: compare the words


def test_the_two_copylist_commands_name_each_other():
    """`snipetech copylist` is read-only research; `snipetech oktech copylist` creates OKTech copy snipers. Each help
    names the other, so "run copylist" cannot reach the one that trades unawares."""
    research, oktech = _words("snipetech copylist"), _words("snipetech oktech")
    assert "read-only research" in research
    assert "not `oktech copylist`, which creates OKTech copy snipers" in research
    assert "copylist: OKTech copy snipers" in oktech
    assert "not `snipetech copylist`, the read-only research" in oktech

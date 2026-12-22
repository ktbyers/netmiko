import re
from unittest.mock import Mock

import pytest

from netmiko.extreme.extreme_exos import ExtremeExosSSH


def _connection(base_prompt: str = "X440G2-AMI") -> ExtremeExosSSH:
    connection = ExtremeExosSSH.__new__(ExtremeExosSSH)
    connection.base_prompt = base_prompt
    return connection


def test_prompt_pattern_ignores_hostname_in_output() -> None:
    """The hostname inside the running configuration must not end the read.

    "configure snmp sysName" carries the hostname, so an unanchored pattern
    matches it before the device has printed the rest of the configuration.
    """
    connection = _connection()
    pattern = connection._prompt_handler(False)

    output = (
        "show configuration\r\n"
        'configure snmp sysName "X440G2-AMI"\r\n'
        "configure vlan default add ports 1\r\n"
        "X440G2-AMI.9 #"
    )
    match = re.search(pattern, output)
    assert match is not None
    assert match.group(0) == "X440G2-AMI.9 #"
    assert match.start() == output.index("X440G2-AMI.9 #")


@pytest.mark.parametrize(
    "prompt_line",
    [
        "X440G2-AMI.3 #",
        "X440G2-AMI.12 #",
        "* X440G2-AMI.7 #",
        "X440G2-AMI.2 >",
        "  X440G2-AMI.5 #",
    ],
)
def test_prompt_pattern_matches_real_prompts(prompt_line: str) -> None:
    pattern = _connection()._prompt_handler(False)

    assert re.search(pattern, f"\r\n{prompt_line}") is not None
    assert re.search(pattern, prompt_line) is not None


def test_prompt_pattern_requires_counter_and_terminator() -> None:
    pattern = _connection()._prompt_handler(False)

    assert re.search(pattern, "X440G2-AMI") is None
    assert re.search(pattern, 'configure snmp sysName "X440G2-AMI"') is None
    assert re.search(pattern, "X440G2-AMI.4") is None


def test_prompt_handler_uses_find_prompt_when_auto_find_prompt() -> None:
    connection = _connection(base_prompt="")
    connection.find_prompt = Mock(return_value="testhost.4 #")  # type: ignore[method-assign]

    pattern = connection._prompt_handler(True)

    assert re.search(pattern, "testhost.11 #") is not None
    assert re.search(pattern, 'sysName "testhost"') is None

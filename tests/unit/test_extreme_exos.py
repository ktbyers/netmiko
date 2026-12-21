import re
from unittest.mock import Mock, patch

import pytest

from netmiko.cisco_base_connection import CiscoSSHConnection
from netmiko.extreme.extreme_exos import ExtremeExosSSH


def _connection(base_prompt: str = "X440G2-AMI") -> ExtremeExosSSH:
    connection = ExtremeExosSSH.__new__(ExtremeExosSSH)
    connection.base_prompt = base_prompt
    connection.set_base_prompt = Mock(return_value=base_prompt)
    return connection


@pytest.mark.parametrize(
    "prompt",
    ["X440G2-AMI.3 #", "X440G2-AMI.12 >", "* X440G2-AMI.4 #", "X440G2-AMI #"],
)
def test_prompt_pattern_matches_real_prompts(prompt: str) -> None:
    pattern = _connection()._exos_prompt_pattern()
    assert re.search(pattern, f"output line\n{prompt}")


def test_prompt_pattern_ignores_hostname_in_output() -> None:
    pattern = _connection()._exos_prompt_pattern()
    output = '#\nconfigure snmp sysName "X440G2-AMI"\nconfigure snmp sysContact "noc"\n'
    assert re.search(pattern, output) is None


def test_send_command_sets_full_prompt_expect_string() -> None:
    connection = _connection()
    with patch.object(CiscoSSHConnection, "send_command", return_value="ok") as parent:
        connection.send_command("show configuration")
    kwargs = parent.call_args.kwargs
    assert kwargs["auto_find_prompt"] is False
    assert kwargs["expect_string"] == connection._exos_prompt_pattern()


def test_send_command_keeps_caller_expect_string() -> None:
    connection = _connection()
    with patch.object(CiscoSSHConnection, "send_command", return_value="ok") as parent:
        connection.send_command("show version", expect_string=r"custom#")
    assert parent.call_args.kwargs["expect_string"] == r"custom#"

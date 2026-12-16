from unittest.mock import Mock

import pytest

from netmiko import ConnectHandler
from netmiko.fortinet.fortinet_ssh import FortinetSSH


FORTINET_VERSION_OUTPUTS = [
    (
        "Version: FortiGate-900F v7.4.12,build2902,260505 (GA.M)\n"
        "Release Version Information: GA\n",
        "v7_or_later",
    ),
    (
        "Version: FortiGate-101F v7.0.11,build0489,230314 (GA.M)\n"
        "Release Version Information: GA\n",
        "v7_or_later",
    ),
    (
        "Version: FortiGate-VM64-KVM v7.4.1,build2463,230830 (GA.F)\n"
        "Release Version Information: GA\n",
        "v7_or_later",
    ),
    (
        "Version: FortiGate-900G v7.6.5,build3651...\nLast reboot reason: warm reboot\n",
        "v7_or_later",
    ),
    (
        "Version: FortiGate-60F v6.4.6,build8755,220121 (GA)\nRelease Version Information: GA\n",
        "v6_or_earlier",
    ),
    ("Version: FortiGate-30E v6.2.4,build1112,200511 (GA)\n", "v6_or_earlier"),
    ("Version                         : v7.6.7-build3737 260601 (GA.M)\n", "v7_or_later"),
]


@pytest.mark.parametrize("output, expected_version", FORTINET_VERSION_OUTPUTS)
def test_determine_os_version(output: str, expected_version: str) -> None:
    connection = FortinetSSH.__new__(FortinetSSH)
    send_command = Mock(return_value=output)
    connection._send_command_str = send_command

    assert connection._determine_os_version() == expected_version
    send_command.assert_called_once_with(
        "get system status | grep Version",
        expect_string=FortinetSSH.prompt_pattern,
    )


@pytest.mark.parametrize(
    "disabled_algorithms, expected_kex",
    [
        pytest.param(None, None, id="default"),
        pytest.param(
            {"kex": ["diffie-hellman-group1-sha1"]}, ["diffie-hellman-group1-sha1"], id="user"
        ),
    ],
)
def test_fortinet_uses_default_kex(disabled_algorithms, expected_kex):
    """Fortinet must not restrict KEX algorithms beyond what the user disables.

    Paramiko's defaults support current FortiOS, including strong-crypto mode.
    A user-supplied kex entry must pass through unchanged.
    """
    connection = ConnectHandler(
        host="testhost",
        device_type="fortinet",
        disabled_algorithms=disabled_algorithms,
        auto_connect=False,  # No need to connect for the test purposes
    )
    assert (connection.disabled_algorithms or {}).get("kex") == expected_kex
    connection.disconnect()


# Captured prompts from issue #3866 (multiple VDOM support): entering a VDOM
# changes the prompt, which used to make send_command time out waiting for
# the exact prompt captured at login.
VDOM_PROMPTS = [
    "no-bgo-fgfw01 #",
    "no-bgo-fgfw01 (vdom) #",
    "no-bgo-fgfw01 (sg-traffic) #",
    "no-bgo-fgfw01 (global) #",
]


def _fortinet_connection(base_prompt: str = "no-bgo-fgfw01 ") -> FortinetSSH:
    connection = FortinetSSH.__new__(FortinetSSH)
    connection.base_prompt = base_prompt
    connection.RESPONSE_RETURN = "\n"
    return connection


@pytest.mark.parametrize("prompt", VDOM_PROMPTS)
def test_prompt_handler_matches_vdom_contexts(prompt: str) -> None:
    import re

    connection = _fortinet_connection()
    pattern = connection._prompt_handler(auto_find_prompt=True)
    assert re.search(pattern, f"some output\n{prompt}")


@pytest.mark.parametrize("prompt", VDOM_PROMPTS)
def test_strip_prompt_removes_vdom_contexts(prompt: str) -> None:
    connection = _fortinet_connection()
    assert connection.strip_prompt(f"output line\n{prompt}") == "output line"


def test_prompt_handler_when_logged_into_vdom() -> None:
    """base_prompt captured inside a VDOM still matches other contexts."""
    import re

    connection = _fortinet_connection(base_prompt="no-bgo-fgfw01 (sg-traffic) ")
    pattern = connection._prompt_handler(auto_find_prompt=True)
    for prompt in VDOM_PROMPTS:
        assert re.search(pattern, prompt)


def test_strip_prompt_keeps_non_prompt_output() -> None:
    connection = _fortinet_connection()
    output = "name: mgmt\nstatus: up"
    assert connection.strip_prompt(output) == output

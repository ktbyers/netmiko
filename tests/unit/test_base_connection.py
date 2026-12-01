#!/usr/bin/env python
import io
import logging
import pytest
import re
import subprocess
import sys
import time
from os.path import dirname, join
from threading import Lock
from unittest.mock import Mock

import paramiko
from netmiko import NetmikoTimeoutException, log, ConnectHandler
from netmiko.base_connection import BaseConnection
from netmiko.netmiko_globals import MAX_PROMPT_LEN

RESOURCE_FOLDER = join(dirname(dirname(__file__)), "etc")


class FakeBaseConnection(BaseConnection):
    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)
        self._session_locker = Lock()


def test_timeout_exceeded():
    """Raise NetmikoTimeoutException if waiting too much"""
    connection = FakeBaseConnection(session_timeout=10)
    start = time.time() - 11
    try:
        connection._timeout_exceeded(start)
    except NetmikoTimeoutException as exc:
        assert isinstance(exc, NetmikoTimeoutException)
        return

    assert False


def test_timeout_not_exceeded():
    """Do not raise NetmikoTimeoutException if not waiting too much"""
    connection = FakeBaseConnection(session_timeout=10)
    start = time.time()
    assert not connection._timeout_exceeded(start)


def test_timeout_invalid_start():
    """Test invalid timeout start value"""
    connection = FakeBaseConnection(session_timeout=10)
    assert not connection._timeout_exceeded(start=0)


def test_use_ssh_file():
    """Update SSH connection parameters based on the SSH "config" file"""
    connection = FakeBaseConnection(
        host="localhost",
        port=22,
        username="",
        password="secret",
        use_keys=True,
        allow_agent=False,
        key_file="/home/user/.ssh/id_rsa",
        timeout=60,
        pkey=None,
        passphrase=None,
        disabled_algorithms=None,
        auth_timeout=None,
        banner_timeout=10,
        conn_timeout=5,
        ssh_config_file=join(RESOURCE_FOLDER, "ssh_config"),
        sock=None,
    )

    connect_dict = connection._connect_params_dict()

    expected = {
        "hostname": "10.10.10.70",
        "port": 8022,
        "username": "admin",
        "password": "secret",
        "look_for_keys": True,
        "allow_agent": False,
        "key_filename": "/home/user/.ssh/id_rsa",
        "timeout": 5,
        "pkey": None,
        "passphrase": None,
        "disabled_algorithms": None,
        "auth_timeout": None,
        "banner_timeout": 10,
    }

    result = connection._use_ssh_config(connect_dict)
    assert "sock" in result
    assert len(result["sock"].cmd) == 5
    assert "nc" in result["sock"].cmd
    del result["sock"]
    assert result == expected


def test_use_ssh_file_proxyjump():
    """Update SSH connection parameters based on the SSH "config" file"""
    connection = FakeBaseConnection(
        host="10.10.10.70",
        port=22,
        username="",
        password="secret",
        use_keys=True,
        allow_agent=False,
        key_file="/home/user/.ssh/id_rsa",
        timeout=60,
        pkey=None,
        passphrase=None,
        disabled_algorithms=None,
        auth_timeout=None,
        conn_timeout=5,
        banner_timeout=10,
        ssh_config_file=join(RESOURCE_FOLDER, "ssh_config_proxyjump"),
        sock=None,
    )

    connect_dict = connection._connect_params_dict()

    expected = {
        "hostname": "10.10.10.70",
        "port": 8022,
        "username": "admin",
        "password": "secret",
        "look_for_keys": True,
        "allow_agent": False,
        "key_filename": "/home/user/.ssh/id_rsa",
        "timeout": 5,
        "pkey": None,
        "passphrase": None,
        "disabled_algorithms": None,
        "auth_timeout": None,
        "banner_timeout": 10,
    }

    result = connection._use_ssh_config(connect_dict)
    assert "sock" in result
    assert "-W" in result["sock"].cmd
    del result["sock"]
    assert result == expected


def test_connect_params_dict():
    """Generate dictionary of Paramiko connection parameters"""
    connection = FakeBaseConnection(
        host="localhost",
        port=22,
        username="user",
        password="secret",
        use_keys=True,
        allow_agent=False,
        key_file="/home/user/.ssh/id_rsa",
        timeout=60,
        pkey=None,
        passphrase=None,
        disabled_algorithms=None,
        auth_timeout=None,
        banner_timeout=10,
        conn_timeout=3,
        ssh_config_file=None,
        sock=None,
    )

    expected = {
        "hostname": "localhost",
        "port": 22,
        "username": "user",
        "password": "secret",
        "look_for_keys": True,
        "allow_agent": False,
        "key_filename": "/home/user/.ssh/id_rsa",
        "timeout": 3,
        "pkey": None,
        "passphrase": None,
        "disabled_algorithms": None,
        "auth_timeout": None,
        "banner_timeout": 10,
        "sock": None,
    }
    result = connection._connect_params_dict()
    assert result == expected


def test_sanitize_nothing():
    """Keep command echo, trailing router prompt and ANSI escape codes"""

    output = """
show cdp neighbors
Capability Codes: R - Router, T - Trans Bridge, B - Source Route Bridge
                  S - Switch, H - Host, I - IGMP, r - Repeater, P - Phone,
                  D - Remote, C - CVTA, M - Two-port Mac Relay

Device ID        Local Intrfce     Holdtme    Capability  Platform  Port ID

Total cdp entries displayed : 0
cisco3#"""

    connection = FakeBaseConnection(
        RESPONSE_RETURN="\n",
        RETURN="\n",
        ansi_escape_codes=False,
        base_prompt="cisco3#",
    )

    result = connection._sanitize_output(
        output,
        strip_command=False,
        command_string="show cdp neighbors\n",
        strip_prompt=False,
    )
    assert result == output


def test_sanitize_output():
    """Strip out command echo, trailing router prompt and ANSI escape codes"""

    output = """
show cdp neighbors
Capability Codes: R - Router, T - Trans Bridge, B - Source Route Bridge
                  S - Switch, H - Host, I - IGMP, r - Repeater, P - Phone,
                  D - Remote, C - CVTA, M - Two-port Mac Relay

Device ID        Local Intrfce     Holdtme    Capability  Platform  Port ID

Total cdp entries displayed : 0
cisco3#"""
    output = output.lstrip()

    expected = """
Capability Codes: R - Router, T - Trans Bridge, B - Source Route Bridge
                  S - Switch, H - Host, I - IGMP, r - Repeater, P - Phone,
                  D - Remote, C - CVTA, M - Two-port Mac Relay

Device ID        Local Intrfce     Holdtme    Capability  Platform  Port ID

Total cdp entries displayed : 0"""
    expected = expected.lstrip()

    connection = FakeBaseConnection(
        RESPONSE_RETURN="\n",
        RETURN="\n",
        ansi_escape_codes=False,
        base_prompt="cisco3#",
    )

    result = connection._sanitize_output(
        output,
        strip_command=True,
        command_string="show cdp neighbors\n",
        strip_prompt=True,
    )
    assert result == expected


def test_select_global_delay_factor():
    """Select the global delay factor"""
    connection = FakeBaseConnection(global_delay_factor=4, fast_cli=False)
    assert connection.select_delay_factor(2) == 4


def test_select_current_delay_factor():
    """Select the current delay factor"""
    connection = FakeBaseConnection(global_delay_factor=4, fast_cli=False)
    assert connection.select_delay_factor(10) == 10


def test_strip_prompt():
    """Strip the trailing router prompt from the output"""
    string = """MyRouter version 1.25.9
myhostname>"""
    connection = FakeBaseConnection(RESPONSE_RETURN="\n", base_prompt="myhostname>")
    result = connection.strip_prompt(string)
    assert result == "MyRouter version 1.25.9"


def test_strip_no_prompt():
    """Strip no prompt from the output"""
    string = """MyRouter version 1.25.9
additional text"""
    connection = FakeBaseConnection(RESPONSE_RETURN="\n", base_prompt="myhostname>")
    result = connection.strip_prompt(string)
    assert result == string


def test_strip_no_backspaces():
    """Strip no backspace characters out of the output"""
    text = "Writing something"
    output = BaseConnection.strip_backspaces(text)
    assert output == "Writing something"


def test_strip_one_backspaces():
    """Strip one backspace character out of the output"""
    text = "Writing\x08something"
    output = BaseConnection.strip_backspaces(text)
    assert output == "Writingsomething"


def test_strip_backspaces():
    """Strip any backspace characters out of the output"""
    text = "Writing\x08something\x08"
    output = BaseConnection.strip_backspaces(text)
    assert output == "Writingsomething"


def test_strip_command():
    """Strip command string from output"""

    output = """show cdp neighbors
Capability Codes: R - Router, T - Trans Bridge, B - Source Route Bridge
                  S - Switch, H - Host, I - IGMP, r - Repeater, P - Phone,
                  D - Remote, C - CVTA, M - Two-port Mac Relay

Device ID        Local Intrfce     Holdtme    Capability  Platform  Port ID

Total cdp entries displayed : 0
cisco3#"""

    command = "show cdp neighbors\n"
    expect = """
Capability Codes: R - Router, T - Trans Bridge, B - Source Route Bridge
                  S - Switch, H - Host, I - IGMP, r - Repeater, P - Phone,
                  D - Remote, C - CVTA, M - Two-port Mac Relay

Device ID        Local Intrfce     Holdtme    Capability  Platform  Port ID

Total cdp entries displayed : 0
cisco3#"""
    expect = expect.lstrip()

    connection = FakeBaseConnection(RESPONSE_RETURN="\n")
    result = connection.strip_command(command, output)
    assert result == expect


def test_strip_command_w_backspaces():
    """Strip command string from output and remove backspaces"""
    output = """echo "hello world"
hello \x08world
myhost\x08name>
"""
    command = 'echo "hello world"'
    expect = """hello world
myhostname>
"""
    connection = FakeBaseConnection(RESPONSE_RETURN="\n")
    result = connection.strip_command(command, output)
    assert result == expect


def test_normalize_linefeeds():
    """Convert combinations of carriage returns and newlines to standardized form."""
    text = """show hostname\r
show version\r\r
show inventory\r\r\r
show interfaces
\r"""
    expected = """show hostname
show version
show inventory
show interfaces
"""
    connection = FakeBaseConnection(RESPONSE_RETURN="\n")
    result = connection.normalize_linefeeds(text)
    assert result == expected


def test_normalize_cmd():
    """Normalize CLI commands to have a single trailing newline"""
    connection = FakeBaseConnection(RETURN="\n")
    result = connection.normalize_cmd("show version \n\n\n ")
    assert result == "show version\n"


def test_unlocking_no_lock():
    """Try unlocking when the lock is already released"""
    connection = FakeBaseConnection()
    assert not connection._session_locker.locked()
    connection._unlock_netmiko_session()
    assert not connection._session_locker.locked()


def test_locking_unlocking():
    """Try to lock and unlock"""
    connection = FakeBaseConnection()
    assert not connection._session_locker.locked()
    connection._lock_netmiko_session()
    assert connection._session_locker.locked()
    connection._unlock_netmiko_session()
    assert not connection._session_locker.locked()


def lock_unlock_timeout(timeout=0):
    """Try to lock when it is already locked"""
    connection = FakeBaseConnection(session_timeout=timeout)
    assert not connection._session_locker.locked()
    connection._lock_netmiko_session()
    assert connection._session_locker.locked()

    try:
        connection._lock_netmiko_session()
    except NetmikoTimeoutException:
        return
    finally:
        assert connection._session_locker.locked()
        connection._unlock_netmiko_session()
        assert not connection._session_locker.locked()

    assert False


def test_lock_timeout():
    """Try to lock when it is already locked"""
    lock_unlock_timeout(0)


def test_lock_timeout_loop():
    """Try to lock when it is already locked, wait 100ms"""
    lock_unlock_timeout(0.2)


def test_strip_ansi_codes():
    connection = FakeBaseConnection(RETURN="\n")
    ansi_codes_to_strip = [
        "\x1b[30m",  # Black
        "\x1b[31m",  # Red
        "\x1b[32m",  # Green
        "\x1b[33m",  # Yellow
        "\x1b[34m",  # Blue
        "\x1b[35m",  # Magenta
        "\x1b[36m",  # Cyan
        "\x1b[37m",  # White
        "\x1b[39m",  # Default(foreground color at startup)
        "\x1b[90m",  # Light Gray
        "\x1b[91m",  # Light Red
        "\x1b[92m",  # Light Green
        "\x1b[93m",  # Light Yellow
        "\x1b[94m",  # Light Blue
        "\x1b[95m",  # Light Magenta
        "\x1b[96m",  # Light Cyan
        "\x1b[97m",  # Light White
        "\x1b[40m",  # Black
        "\x1b[41m",  # Red
        "\x1b[42m",  # Green
        "\x1b[43m",  # Yellow
        "\x1b[44m",  # Blue
        "\x1b[45m",  # Magenta
        "\x1b[46m",  # Cyan
        "\x1b[47m",  # White
        "\x1b[49m",  # Default(background color at startup)
        "\x1b[100m",  # Light Gray
        "\x1b[101m",  # Light Red
        "\x1b[102m",  # Light Green
        "\x1b[103m",  # Light Yellow
        "\x1b[104m",  # Light Blue
        "\x1b[105m",  # Light Magenta
        "\x1b[106m",  # Light Cyan
        "\x1b[107m",  # Light White
        "\x1b[1;5H",  # code_position_cursor r"\[\d+;\d+H"
        "\x1b[?25h",  # code_show_cursor
        "\x1b[K",  # code_erase_line_end
        "\x1b[2K",  # code_erase_line
        "\x1b[K",  # code_erase_start_line
        "\x1b[1;2r",  # code_enable_scroll
        "\x1b[1M",  # code_carriage_return
        "\x1b[?7l",  # code_disable_line_wrapping
        "\x1b[?7l",  # code_reset_mode_screen_options
        "\x1b[00m",  # code_reset_graphics_mode
        "\x1b[J",  # code_erase_display
        "\x1b[6n",  # code_get_cursor_position
        "\x1b[m",  # code_cursor_position
        "\x1b[J",  # code_erase_display
        "\x1b[0m",  # code_attrs_off
        "\x1b[7m",  # code_reverse
        "\x1b[c",  # code_query_device
        "\x1b[?2004h",  # code_enable_bracketed_paste_mode
        "\x1b[?2004l",  # code_disable_bracketed_paste_mode
        "\x1b[1;34m",  # code_graphics_mode5
    ]
    for ansi_code in ansi_codes_to_strip:
        assert connection.strip_ansi_escape_codes(ansi_code) == ""

    # code_insert_line must be substituted with n-returns
    ansi_insert_line = "\x1b[1L"
    assert connection.strip_ansi_escape_codes(ansi_insert_line) == "\n"
    ansi_insert_line = "\x1b[3L"
    assert connection.strip_ansi_escape_codes(ansi_insert_line) == "\n\n\n"

    # code_next_line must be substituted with a return
    assert connection.strip_ansi_escape_codes("\x1bE") == "\n"


def test_remove_SecretsFilter_after_disconnection():
    connection = BaseConnection(
        host="testhost",  # Enter the hostname to pass initialization
        auto_connect=False,  # No need to connect for the test purposes
    )
    connection.disconnect()

    assert not log.filters


def test_fortinet_kex_values():
    """Verify KEX override in Fortinet driver works properly"""
    connection = ConnectHandler(
        host="testhost",
        device_type="fortinet",
        auto_connect=False,  # No need to connect for the test purposes
    )
    paramiko_transport = getattr(paramiko, "Transport")
    paramiko_default_kex = set(paramiko_transport._preferred_kex)

    allowed_fortinet_kex = set(connection.preferred_kex)
    disabled_kex = list(paramiko_default_kex - allowed_fortinet_kex)
    allowed_kex = paramiko_default_kex & allowed_fortinet_kex

    # Ensure disabled_kex matches expectations
    assert disabled_kex == connection.disabled_algorithms.get("kex", [])
    # Ensure allowed_kex is not an empty set
    assert allowed_kex

    connection.disconnect()


def test_disable_sha2_fix():
    """
    Verify SHA2 fix works properly; test with fortinet device_type as it is more of an edge
    case.
    """
    connection = ConnectHandler(
        host="testhost",
        device_type="fortinet",
        disable_sha2_fix=True,
        auto_connect=False,  # No need to connect for the test purposes
    )
    paramiko_transport = getattr(paramiko, "Transport")

    # Verify fortinet kex fix and disable_sha2_fix work properly together
    paramiko_default_kex = set(paramiko_transport._preferred_kex)
    allowed_fortinet_kex = set(connection.preferred_kex)
    disabled_kex = list(paramiko_default_kex - allowed_fortinet_kex)
    allowed_kex = paramiko_default_kex & allowed_fortinet_kex

    # Ensure disabled_kex matches expectations
    assert disabled_kex == connection.disabled_algorithms.get("kex", [])
    # Ensure allowed_kex is not an empty set
    assert allowed_kex

    # Verify 'sha2' algorithms have been disabled
    paramiko_default_pubkeys = set(paramiko_transport._preferred_keys)
    disabled_pubkey_algos = set(connection.disabled_algorithms.get("pubkeys", []))

    allowed_pubkeys = paramiko_default_pubkeys - disabled_pubkey_algos
    # Check allowed_pubkeys is not an empty set
    assert allowed_pubkeys
    # Check both 'sha2' pubkeys are not in allowed_pubkeys
    assert {"rsa-sha2-512", "rsa-sha2-256"} & allowed_pubkeys == set()

    connection.disconnect()


TEST_CASES = [
    ("some important data\n--{ running }--[  ]--\nA:srl1#", "some important data"),
    (
        "more data\nsome important data\n--{ running }--[  ]--\nA:srl1#",
        "more data\nsome important data",
    ),
    (
        "more data\nsome important data\n--{ candidate private private-admin }--[  ]--\nA:srl1#",
        "more data\nsome important data",
    ),
    (
        "more data\nsome important data\n--{ candidate private private-admin }--[  ]--\nA:srl1#",
        "more data\nsome important data",
    ),
    (
        """
{
  "basic system info": {
    "Hostname": "srl1",
    "Chassis Type": "7220 IXR-D2L",
    "Part Number": "Sim Part No.",
    "Serial Number": "Sim Serial No.",
    "System HW MAC Address": "1A:03:00:FF:00:00",
    "OS": "SR Linux",
    "Software Version": "v24.7.2",
    "Build Number": "319-g64b71941f7",
    "Architecture": "<Unknown>",
    "Last Booted": "2024-11-01T17:21:00.164Z",
    "Total Memory": "<Unknown>",
    "Free Memory": "<Unknown>"
  }
}

--{ running }--[  ]--
A:srl1#""",
        """
{
  "basic system info": {
    "Hostname": "srl1",
    "Chassis Type": "7220 IXR-D2L",
    "Part Number": "Sim Part No.",
    "Serial Number": "Sim Serial No.",
    "System HW MAC Address": "1A:03:00:FF:00:00",
    "OS": "SR Linux",
    "Software Version": "v24.7.2",
    "Build Number": "319-g64b71941f7",
    "Architecture": "<Unknown>",
    "Last Booted": "2024-11-01T17:21:00.164Z",
    "Total Memory": "<Unknown>",
    "Free Memory": "<Unknown>"
  }
}
""",
    ),
]


@pytest.mark.parametrize("test_string,expected", TEST_CASES)
def test_nokiasrl_prompt_stripping(test_string, expected):
    conn = ConnectHandler(
        host="testhost",
        device_type="nokia_srl",
        auto_connect=False,  # No need to connect for the test purposes
    )
    result = conn.strip_prompt(a_string=test_string)
    assert result == expected


class FakeConfigConnection(FakeBaseConnection):
    """Device that never enters config mode and replies with self.device_reply."""

    def check_config_mode(self, *args, **kwargs):
        return False

    def write_channel(self, out_data):
        pass

    def read_until_pattern(self, *args, **kwargs):
        return ""

    def read_until_prompt(self, *args, **kwargs):
        return self.device_reply


def test_config_mode_failure_includes_device_output():
    """config_mode() failure should surface what the device actually said."""
    device_reply = (
        "configure terminal\n%% Running configuration store is locked by other client\nrouter#"
    )
    connection = FakeConfigConnection(
        global_cmd_verify=False, RETURN="\n", device_reply=device_reply
    )
    with pytest.raises(ValueError) as exc:
        connection.config_mode(config_command="configure terminal")
    assert "Failed to enter configuration mode." in str(exc.value)
    assert "locked by other client" in str(exc.value)


@pytest.mark.parametrize("device_reply", ["", "   ", "\n\n"])
def test_config_mode_failure_without_device_output(device_reply):
    """With no device output, the message stays exactly as it was before."""
    connection = FakeConfigConnection(
        global_cmd_verify=False, RETURN="\n", device_reply=device_reply
    )
    with pytest.raises(ValueError) as exc:
        connection.config_mode(config_command="configure terminal")
    assert str(exc.value) == "Failed to enter configuration mode."


def prompt_connection(device_output):
    """Return a fake connection whose mocked read_until_pattern() returns device_output."""
    connection = FakeBaseConnection(
        RESPONSE_RETURN="\n", RETURN="\n", global_delay_factor=1, fast_cli=False
    )
    connection.clear_buffer = Mock(return_value="")
    connection.write_channel = Mock()
    # 1st call (find_prompt) returns device_output; 2nd call returns "".
    connection.read_until_pattern = Mock(side_effect=[device_output, ""])
    return connection


@pytest.mark.parametrize(
    "prompt_line, expected",
    [
        pytest.param("router1#", "router1#", id="normal"),
        pytest.param(
            "r" * (MAX_PROMPT_LEN - 1) + "#", "r" * (MAX_PROMPT_LEN - 1) + "#", id="at-limit"
        ),
        pytest.param(
            "x" + "r" * (MAX_PROMPT_LEN - 1) + "#",
            "r" * (MAX_PROMPT_LEN - 1) + "#",
            id="over-limit",
        ),
        pytest.param("a" * 100_000 + "b#", "a" * (MAX_PROMPT_LEN - 2) + "b#", id="huge"),
    ],
)
def test_find_prompt_length_is_bounded(prompt_line, expected):
    """find_prompt() must keep at most MAX_PROMPT_LEN characters of the prompt line.

    The device chooses its prompt, and the prompt is used in regex searches whose
    cost grows with its length. The tail is kept because it delimits command output.
    """
    connection = prompt_connection(device_output=f"show clock\n{prompt_line}")
    assert connection.find_prompt(pattern="#") == expected


def test_long_prompt_search_is_bounded():
    """A huge device prompt must not make the enable-style prompt search run for minutes.

    The prompt is escaped into an alternation searched with re.IGNORECASE, whose cost
    is len(prompt) * len(output). The search runs in a subprocess killed after five
    seconds, so a regression fails this test instead of hanging pytest.
    """
    connection = prompt_connection(device_output="a" * 80_000 + "b#")
    connection.set_base_prompt()
    connection.read_until_prompt_or_pattern(
        pattern="#", re_flags=re.IGNORECASE, read_entire_line=True
    )
    kwargs = connection.read_until_pattern.call_args.kwargs
    search_code = (
        "import re, sys\n"
        "match = re.search(sys.argv[1], sys.stdin.read(), flags=int(sys.argv[2]))\n"
        "sys.exit(0 if match is None else 1)\n"
    )
    try:
        result = subprocess.run(
            args=[
                # Same Python interpreter and virtual environment running pytest.
                sys.executable,
                "-c",
                search_code,
                kwargs["pattern"],
                str(int(kwargs["re_flags"])),
            ],
            input="enable\n" + "a" * 320_000,
            text=True,
            capture_output=True,
            timeout=5,
            check=False,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("Prompt search exceeded the 5-second subprocess limit", pytrace=False)
    assert result.returncode == 0, result.stderr or "Hostile output matched the prompt"


def secret_connection(secret, sink):
    """Return an unconnected BaseConnection with a write-recording session log."""
    connection = BaseConnection(
        host="testhost",
        secret=secret,
        auto_connect=False,
        session_log=sink,
        session_log_record_writes=True,
    )
    connection.channel = Mock()
    return connection


@pytest.mark.parametrize(
    "secret",
    [
        pytest.param("Zq7-enable", id="no-whitespace"),
        pytest.param("Zq7-enable\n", id="newline"),
        pytest.param("Zq7-enable\r\n", id="crlf"),
        pytest.param("Zq7-enable \t", id="space-tab"),
    ],
)
@pytest.mark.parametrize("send", ["normalized", "unstripped"])
def test_enable_secret_redacted_in_logs(secret, send, caplog):
    """The enable secret must be masked in debug and session logs as actually sent.

    normalize_cmd() strips trailing whitespace, so a secret read from a file with a
    trailing newline was sent in a form redaction did not match. Some drivers send it
    unstripped, so both forms are checked.
    """
    caplog.set_level(logging.DEBUG, logger="netmiko")
    sink = io.BytesIO()
    connection = secret_connection(secret=secret, sink=sink)
    connection.read_until_prompt = Mock(return_value="")
    if send == "normalized":
        connection.enable_secret_handler(pattern="ssword", output="Password:")
    else:
        connection.write_channel(secret + connection.RETURN)
    connection.disconnect()
    session_text = sink.getvalue().decode("utf-8")
    for text in (caplog.text, session_text):
        assert "Zq7-enable" not in text
        assert "********" in text


@pytest.mark.parametrize("field", ["password", "secret"])
@pytest.mark.parametrize("value", [" ", "\n", "\r\n", " \t "])
def test_whitespace_only_credentials_rejected(field, value):
    """A password or secret consisting only of whitespace must be rejected.

    It is almost certainly a mistake (e.g. a blank line read from a file), and it
    would otherwise be used as a log-redaction string that masks ordinary whitespace.
    """
    with pytest.raises(ValueError, match=f"{field} must not be entirely whitespace"):
        BaseConnection(host="testhost", auto_connect=False, **{field: value})


@pytest.mark.parametrize("field, value", [("password", None), ("password", ""), ("secret", "")])
def test_empty_credentials_allowed(field, value):
    """Unset or empty credentials must still be accepted.

    Many devices and key-based logins use no password or enable secret.
    """
    connection = BaseConnection(host="testhost", auto_connect=False, **{field: value})
    assert getattr(connection, field) == value
    connection.disconnect()

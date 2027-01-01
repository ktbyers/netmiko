from typing import List
from unittest.mock import Mock

import pytest

from netmiko.exceptions import NetmikoAuthenticationException
from netmiko.huawei.huawei import HuaweiTelnet

# "|" marks a pause: the device sends what follows it with the next read
USERNAME_PROMPT = "\nLogin authentication\n\n\nUsername:"
PASSWORD_PROMPT = "admin\nPassword:"
WELCOME = (
    "\nInfo: The max number of VTY users is 10.\n"
    "      The current login time is 2022-10-11 09:00:00.\n<huawei1>"
)


def telnet_connection(
    monkeypatch: pytest.MonkeyPatch, first_output: str, responses: List[str]
) -> HuaweiTelnet:
    """Connection to a device that answers every write with the next response."""
    connection = HuaweiTelnet(
        host="localhost",
        username="admin",
        password="secret",
        auto_connect=False,
        read_timeout_override=0.5,
    )
    connection.remote_conn = Mock()
    pending = first_output.split("|")
    monkeypatch.setattr(
        connection,
        "write_channel",
        Mock(side_effect=lambda _: pending.extend(responses.pop(0).split("|"))),
    )

    def read_channel() -> str:
        output = connection._read_buffer + (pending.pop(0) if pending else "")
        connection._read_buffer = ""
        return output

    monkeypatch.setattr(connection, "read_channel", read_channel)
    return connection


@pytest.mark.parametrize(
    "rejection",
    [
        "\nError: Authentication failed.\nError:Logged Fail!\n"
        "Please retry after 5 seconds.\nUsername:",
        "\nError: Authentication failed.\n|User|name|:",
        "\nError: Authentication failed.\n\nPassword:",
        "\rUsername:",
        "Username:",
        "******|Username: ",
    ],
)
def test_telnet_login_rejected_credentials(monkeypatch: pytest.MonkeyPatch, rejection: str) -> None:
    connection = telnet_connection(monkeypatch, USERNAME_PROMPT, [PASSWORD_PROMPT, rejection])

    with pytest.raises(NetmikoAuthenticationException, match="Login failed: localhost"):
        connection.telnet_login(delay_factor=0.1)
    connection.remote_conn.close.assert_called_once_with()


@pytest.mark.parametrize(
    "first_output, responses",
    [
        (USERNAME_PROMPT, [PASSWORD_PROMPT, WELCOME]),
        # A line of the welcome text that ends like a prompt
        (USERNAME_PROMPT, [PASSWORD_PROMPT, "\nLast login username:| admin\n<huawei1>"]),
        # A line of the welcome text that starts like a prompt and arrives in two parts
        (USERNAME_PROMPT, [PASSWORD_PROMPT, "\nUsername:| admin\n<huawei1>"]),
        (USERNAME_PROMPT, [PASSWORD_PROMPT, "\nPassword:| expires in 3 days\n<huawei1>"]),
        # The banner matches username_pattern and pwd_pattern before the real prompts
        ("\nEnter your username and password\n\nUsername:", [PASSWORD_PROMPT + "|", WELCOME]),
    ],
)
def test_telnet_login_accepted_credentials(
    monkeypatch: pytest.MonkeyPatch, first_output: str, responses: List[str]
) -> None:
    connection = telnet_connection(monkeypatch, first_output, responses)

    assert connection.telnet_login().endswith("<huawei1>")
    connection.remote_conn.close.assert_not_called()

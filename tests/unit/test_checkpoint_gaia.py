from unittest.mock import Mock

from netmiko.checkpoint.checkpoint_gaia_ssh import CheckPointGaiaSSH


def make_connection() -> CheckPointGaiaSSH:
    connection = CheckPointGaiaSSH.__new__(CheckPointGaiaSSH)
    connection.RETURN = "\n"
    connection.secret = "secret"
    connection.global_delay_factor = 0
    connection.write_channel = Mock()
    connection.read_until_pattern = Mock(return_value="[Expert@gw:0]#")
    return connection


def test_enable_secret_handler_without_password_prompt() -> None:
    connection = make_connection()

    output = connection.enable_secret_handler(
        pattern="expert password", output="expert\n[Expert@gw:0]#"
    )

    assert output == ""
    connection.write_channel.assert_not_called()


def test_enable_secret_handler_sends_secret() -> None:
    connection = make_connection()

    output = connection.enable_secret_handler(
        pattern="expert password", output="expert\nEnter expert password:"
    )

    assert output == "[Expert@gw:0]#"
    assert connection.write_channel.call_args_list[0].args == ("secret",)

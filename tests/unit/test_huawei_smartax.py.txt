from unittest.mock import MagicMock, patch

import pytest

from netmiko.exceptions import NetmikoAuthenticationException
from netmiko.huawei.huawei_smartax import HuaweiSmartAXSSH


def _make_conn(
    chunks: list[str | Exception],
    username: str = "admin",
    password: str | None = "secret",
    host: str = "192.0.2.1",
) -> tuple[HuaweiSmartAXSSH, list[str], MagicMock]:
    conn = object.__new__(HuaweiSmartAXSSH)
    conn.host = host
    conn.username = username
    conn.password = password
    conn.global_delay_factor = 1.0
    conn.fast_cli = False
    conn._legacy_mode = False
    conn.TELNET_RETURN = "\r\n"

    remote_conn = MagicMock()
    conn.remote_conn = remote_conn

    queue = list(chunks)
    written: list[str] = []

    def fake_read_channel() -> str:
        if not queue:
            return ""
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def fake_write_channel(out_data: str) -> None:
        written.append(out_data)

    conn.read_channel = fake_read_channel  # type: ignore[method-assign]
    conn.write_channel = fake_write_channel  # type: ignore[method-assign]
    return conn, written, remote_conn


def test_telnet_login_does_not_re_send_username_on_post_login_banner() -> None:
    """Reproduces #3786: post-login banner with 'login'/'user name' must not echo username."""
    chunks: list[str | Exception] = [
        "\r\n>>User name:",
        "\r\n>>User password:",
        "\r\n  Huawei Integrated Access Software\r\n",
        "  Last login: 2026-01-01 12:00:00 from 10.0.0.1\r\n",
        "  User name: admin\r\n",
        "\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "Last login: 2026-01-01 12:00:00 from 10.0.0.1" in output
    assert "User name: admin" in output
    assert "MA5800>" in output
    assert written == ["admin\r", "secret\r"]


def test_telnet_login_does_not_re_send_password_on_post_login_banner() -> None:
    """Post-login banner mentioning 'password' must not re-send password."""
    chunks: list[str | Exception] = [
        "\r\n>>User name:",
        "\r\n>>User password:",
        "\r\n  Huawei Integrated Access Software\r\n",
        "\r\n  Your password will expire in 30 days.\r\n",
        "\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "Your password will expire in 30 days." in output
    assert "MA5800>" in output
    assert written == ["admin\r", "secret\r"]


def test_telnet_login_ignores_pre_login_motd_banner() -> None:
    """Pre-login MOTD mentioning 'login' or 'password' must not trigger early writes."""
    chunks: list[str | Exception] = [
        "\r\nUnauthorized login prohibited. Do not share your password.\r\n",
        "\r\n>>User name:",
        "\r\n>>User password:",
        "\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "MA5800>" in output
    assert written == ["admin\r", "secret\r"]


def test_telnet_login_already_authenticated_with_last_login_banner() -> None:
    """Active prompt with Last login banner returns without sending credentials."""
    chunks: list[str | Exception] = [
        "\r\n  Last login: 2026-01-01 12:00:00\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "MA5800>" in output
    assert written == []


def test_telnet_login_split_prompts_across_chunks() -> None:
    """Username and password prompts split across read_channel chunks still match."""
    chunks: list[str | Exception] = [
        "\r\n>>User ",
        "name:",
        "\r\n>>User pass",
        "word:",
        "\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "MA5800>" in output
    assert written == ["admin\r", "secret\r"]


def test_telnet_login_password_prompt_delayed_across_reads() -> None:
    """Slow response between username and password prompts still logs in once."""
    chunks: list[str | Exception] = [
        "\r\n>>User name:",
        "",
        "\r\n>>User password:",
        "\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "MA5800>" in output
    assert written == ["admin\r", "secret\r"]


def test_telnet_login_password_only() -> None:
    """Password-only Telnet login works without a username prompt."""
    chunks: list[str | Exception] = [
        "\r\nPassword: ",
        "\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "MA5800>" in output
    assert written == ["secret\r"]


def test_telnet_login_primary_prompt_terminator() -> None:
    """Primary prompt terminator '#' returns cleanly."""
    chunks: list[str | Exception] = [
        "\r\n>>User name:",
        "\r\n>>User password:",
        "\r\nMA5800#",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "MA5800#" in output
    assert written == ["admin\r", "secret\r"]


def test_telnet_login_answers_post_login_yes_no_banner() -> None:
    """Post-login YES/NO banner is answered in telnet_login before returning the prompt."""
    chunks: list[str | Exception] = [
        "\r\n>>User name:",
        "\r\n>>User password:",
        "\r\n  Huawei Integrated Access Software\r\n",
        "  Do you want to continue? (YES/NO): ",
        "\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "YES/NO" in output
    assert "MA5800>" in output
    assert written == ["admin\r", "secret\r", "yes\r\n"]


def test_telnet_login_allows_reprompt_retry() -> None:
    """Legitimate re-prompt for username/password after failure can retry."""
    chunks: list[str | Exception] = [
        "\r\n>>User name:",
        "\r\n>>User password:",
        "\r\n  Username or password invalid.\r\n",
        "\r\n>>User name:",
        "",
        "\r\n>>User password:",
        "\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "MA5800>" in output
    assert written == ["admin\r", "secret\r", "admin\r", "secret\r"]


@pytest.mark.parametrize(
    "prompt",
    [">>User name:", ">>User name: ", "Username:", "Login:", "user:"],
)
def test_telnet_login_username_variants(prompt: str) -> None:
    """Supports standard Huawei/Telnet username prompt variants."""
    chunks: list[str | Exception] = [
        f"\r\n{prompt}",
        "\r\n>>User password:",
        "\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "MA5800>" in output
    assert written == ["admin\r", "secret\r"]


def test_telnet_login_last_try_recovers_prompt() -> None:
    """Prompt arriving after the final TELNET_RETURN is accepted."""
    # max_loops=3 -> inner_loops=1, outer_loops=3 -> 3 inner reads + 1 final read
    chunks: list[str | Exception] = ["", "", "", "\r\nMA5800>"]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login(max_loops=3)

    assert "MA5800>" in output
    assert written == ["\r\n"] * 3


def test_telnet_login_small_max_loops_still_reads() -> None:
    """max_loops < 3 still executes at least one inner read iteration."""
    chunks: list[str | Exception] = ["\r\nMA5800>"]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login(max_loops=1)

    assert "MA5800>" in output
    assert written == []


def test_telnet_login_eof_raises_auth_exception() -> None:
    """EOFError during Telnet login closes connection and raises auth exception."""
    conn, written, remote_conn = _make_conn([EOFError()])
    with patch("time.sleep"):
        with pytest.raises(NetmikoAuthenticationException, match="Login failed: 192.0.2.1"):
            conn.telnet_login()

    assert written == []
    remote_conn.close.assert_called_once()


def test_telnet_login_timeout_raises_auth_exception() -> None:
    """Exhausted loops close connection and raise NetmikoAuthenticationException."""
    conn, written, remote_conn = _make_conn([])
    with patch("time.sleep"):
        with pytest.raises(NetmikoAuthenticationException, match="Login failed: 192.0.2.1"):
            conn.telnet_login(max_loops=6)

    assert written == ["\r\n"] * 3
    remote_conn.close.assert_called_once()


def test_telnet_login_missing_password_raises_auth_exception() -> None:
    """None password at password prompt raises NetmikoAuthenticationException."""
    chunks: list[str | Exception] = [
        "\r\n>>User name:",
        "\r\n>>User password:",
    ]
    conn, written, remote_conn = _make_conn(chunks, password=None)
    with patch("time.sleep"):
        with pytest.raises(NetmikoAuthenticationException, match="Login failed: 192.0.2.1"):
            conn.telnet_login()

    assert written == ["admin\r"]
    remote_conn.close.assert_called_once()


def test_telnet_login_ignores_multiline_banner_with_trailing_colon() -> None:
    """Banners with trailing colon followed by another line must not trigger writes."""
    chunks: list[str | Exception] = [
        "\r\nUnauthorized login:\r\nPlease disconnect.\r\n",
        "\r\nRules for password:\r\n1. Use 12 chars.\r\n",
        "\r\n>>User name:",
        "\r\n>>User password:",
        "\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "MA5800>" in output
    assert written == ["admin\r", "secret\r"]


def test_telnet_login_ignores_hash_divider_before_username_prompt() -> None:
    """A pre-login banner divider ending in '#' must not look like an active prompt."""
    chunks: list[str | Exception] = [
        "################################\r\n>>User name:",
        "\r\n>>User password:",
        "\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "MA5800>" in output
    assert written == ["admin\r", "secret\r"]


def test_telnet_login_ignores_standalone_hash_divider_chunk() -> None:
    """A banner divider chunk ending in '#'\r\n must not trigger early return."""
    chunks: list[str | Exception] = [
        "################################\r\n",
        "\r\n>>User name:",
        "\r\n>>User password:",
        "\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "MA5800>" in output
    assert written == ["admin\r", "secret\r"]


def test_telnet_login_ignores_split_last_login_banner_chunk() -> None:
    """A chunk ending right at 'Last login:' must not echo the username."""
    chunks: list[str | Exception] = [
        "\r\n>>User name:",
        "\r\n>>User password:",
        "\r\n  Last login:",
        " 2026-01-01 12:00:00 from 10.0.0.1\r\n",
        "\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "Last login: 2026-01-01 12:00:00 from 10.0.0.1" in output
    assert "MA5800>" in output
    assert written == ["admin\r", "secret\r"]


def test_telnet_login_ignores_split_post_login_username_chunk() -> None:
    """Split post-login 'User name:' chunk must not echo username into the CLI."""
    chunks: list[str | Exception] = [
        "\r\n>>User name:",
        "\r\n>>User password:",
        "\r\n  User name:",
        " admin\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "User name: admin" in output
    assert "MA5800>" in output
    assert written == ["admin\r", "secret\r"]


def test_telnet_login_ignores_split_post_login_password_chunk() -> None:
    """Split post-login 'password:' chunk must not echo password into the CLI."""
    chunks: list[str | Exception] = [
        "\r\n>>User name:",
        "\r\n>>User password:",
        "\r\n  Last changed password:",
        " 2026-01-01\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "Last changed password: 2026-01-01" in output
    assert "MA5800>" in output
    assert written == ["admin\r", "secret\r"]


@pytest.mark.parametrize(
    "banner_line",
    ["### WARNING ###\r\n", "====>\r\n", ">>>\r\n"],
)
def test_telnet_login_ignores_banner_divider_lines(banner_line: str) -> None:
    """Banner lines with trailing '#' or '>' must not be treated as CLI prompts."""
    chunks: list[str | Exception] = [
        banner_line,
        "\r\n>>User name:",
        "\r\n>>User password:",
        "\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login()

    assert "MA5800>" in output
    assert written == ["admin\r", "secret\r"]


def test_telnet_login_no_extra_return_when_prompt_arrives_in_followup_read() -> None:
    """Prompt arriving in follow-up read returns immediately.

    The single "\r\n" comes from the outer=0 loop boundary before the follow-up
    read in outer=1; no additional TELNET_RETURN is sent after the prompt arrives.
    """
    chunks: list[str | Exception] = [
        "\r\n>>User name:",
        "\r\n>>User password:",
        "\r\n  Welcome\r\n",
        "\r\n  User name:",
        " admin\r\nMA5800>",
    ]
    conn, written, _ = _make_conn(chunks)
    with patch("time.sleep"):
        output = conn.telnet_login(max_loops=3)

    assert "MA5800>" in output
    assert written == ["admin\r", "secret\r", "\r\n"]

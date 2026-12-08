"""A connect that fails after SSH authentication must not leave the session open.

ConnectHandler() raises out of the constructor, so the caller has no object to
disconnect: Netmiko has to clean up after itself, as it already does for
authentication failures and in _try_session_preparation().
"""

import socket
import threading

import paramiko
import pytest

from netmiko import ConnectHandler
from netmiko.exceptions import ReadTimeout


class _Server(paramiko.ServerInterface):
    def __init__(self, allow_shell):
        self.allow_shell = allow_shell

    def get_allowed_auths(self, username):
        return "password"

    def check_auth_password(self, username, password):
        return paramiko.AUTH_SUCCESSFUL

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED

    def check_channel_pty_request(self, *args):
        return True

    def check_channel_shell_request(self, channel):
        return self.allow_shell


@pytest.fixture(scope="module")
def host_key():
    return paramiko.RSAKey.generate(2048)


@pytest.fixture
def silent_ssh_server(host_key):
    """An SSH server that accepts any login and never sends a byte on the shell."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    transports = []
    state = {"allow_shell": True}

    def serve():
        while True:
            try:
                conn, _ = listener.accept()
            except OSError:
                return
            transport = paramiko.Transport(conn)
            transport.add_server_key(host_key)
            transport.start_server(server=_Server(state["allow_shell"]))
            transports.append(transport)

    threading.Thread(target=serve, daemon=True).start()
    yield listener.getsockname()[1], state
    listener.close()
    for transport in transports:
        transport.close()


def _open_client_transports():
    return [
        t
        for t in threading.enumerate()
        if isinstance(t, paramiko.Transport) and not t.server_mode and t.is_active()
    ]


def _assert_no_session_left(before):
    leaked = [t for t in _open_client_transports() if t not in before]
    for transport in leaked:
        transport.close()
    assert leaked == []


def test_login_handler_failure_closes_session(silent_ssh_server):
    """MikroTik waits in special_login_handler() for a prompt that never comes."""
    port, _ = silent_ssh_server
    before = _open_client_transports()
    with pytest.raises(ReadTimeout):
        ConnectHandler(
            device_type="mikrotik_routeros",
            host="127.0.0.1",
            port=port,
            username="admin",
            password="pw",
            read_timeout_override=1,
        )
    _assert_no_session_left(before)


def test_invoke_shell_failure_closes_session(silent_ssh_server):
    """The device authenticates the user but refuses the interactive shell."""
    port, state = silent_ssh_server
    state["allow_shell"] = False
    before = _open_client_transports()
    with pytest.raises(paramiko.SSHException):
        ConnectHandler(
            device_type="cisco_ios",
            host="127.0.0.1",
            port=port,
            username="admin",
            password="pw",
        )
    _assert_no_session_left(before)

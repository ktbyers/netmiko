import socket
import threading
from unittest.mock import Mock

import paramiko
import pytest

from netmiko import ConnectHandler, NetmikoAuthenticationException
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


# What FortiOS / FortiSwitchOS 7.6+ offers with "set strong-crypto enable".
STRONG_CRYPTO_KEX = {
    "curve25519-sha256@libssh.org",
    "ecdh-sha2-nistp256",
    "ecdh-sha2-nistp384",
    "ecdh-sha2-nistp521",
    "diffie-hellman-group14-sha256",
    "diffie-hellman-group16-sha512",
}


class _RejectingServer(paramiko.ServerInterface):
    def get_allowed_auths(self, username):
        return "password"

    def check_auth_password(self, username, password):
        return paramiko.AUTH_FAILED


@pytest.fixture
def strong_crypto_ssh_server():
    """An SSH server that offers only modern KEX and rejects every login."""
    host_key = paramiko.RSAKey.generate(2048)
    legacy_kex = [k for k in paramiko.Transport._preferred_kex if k not in STRONG_CRYPTO_KEX]
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    transports = []

    def serve():
        while True:
            try:
                conn, _ = listener.accept()
            except OSError:
                return
            transport = paramiko.Transport(conn, disabled_algorithms={"kex": legacy_kex})
            transport.add_server_key(host_key)
            transports.append(transport)
            try:
                transport.start_server(server=_RejectingServer())
            except paramiko.SSHException:
                pass

    threading.Thread(target=serve, daemon=True).start()
    yield listener.getsockname()[1]
    listener.close()
    for transport in transports:
        transport.close()


def test_connect_negotiates_kex_with_strong_crypto(strong_crypto_ssh_server):
    """The KEX exchange must succeed, so the connect fails at authentication."""
    with pytest.raises(NetmikoAuthenticationException):
        ConnectHandler(
            device_type="fortinet",
            host="127.0.0.1",
            port=strong_crypto_ssh_server,
            username="admin",
            password="wrong",
        )

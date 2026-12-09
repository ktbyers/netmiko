#!/usr/bin/env python
import sys
import pytest
import logging
from netmiko import ConnectHandler, ConnLogOnly, ConnUnify
from netmiko import NetmikoAuthenticationException
from netmiko import NetmikoTimeoutException
from netmiko import ConnectionException
from netmiko import TelnetFallback
import importlib

# The package re-exports a function named `ssh_dispatcher`, which shadows the
# module of the same name, so fetch the module object explicitly.
ssh_dispatcher_module = importlib.import_module("netmiko.ssh_dispatcher")

is_linux = sys.platform == "linux" or sys.platform == "linux2"
skip_if_not_linux = pytest.mark.skipif(not is_linux, reason="Test Requires Linux")

# Fictional devices that will fail
DEVICE1 = {
    "host": "localhost",
    "device_type": "linux",
    "username": "bogus",
    "password": "bogus",
}

DEVICE2 = {
    "host": "localhost",
    "device_type": "linux",
    "username": "bogus",
    "password": "bogus",
    "port": 8022,
}


@skip_if_not_linux
def test_connecthandler_auth_failure():
    with pytest.raises(NetmikoAuthenticationException):
        net_connect = ConnectHandler(**DEVICE1)  # noqa


def test_connecthandler_timeout():
    with pytest.raises(NetmikoTimeoutException):
        net_connect = ConnectHandler(**DEVICE2)  # noqa


@pytest.mark.parametrize("device_type", ["cisco_ios_telnet", "arista_eos_telnet"])
def test_telnetfallback_reraises_timeout_for_telnet_device_type(monkeypatch, device_type):
    """A device_type that is neither a base platform nor suffixed with _ssh must
    propagate the original failure instead of raising UnboundLocalError."""

    def raise_timeout(*args, **kwargs):
        raise NetmikoTimeoutException("TCP connection to device failed.")

    monkeypatch.setattr(ssh_dispatcher_module, "ConnectHandler", raise_timeout)

    with pytest.raises(NetmikoTimeoutException):
        TelnetFallback(
            host="localhost",
            device_type=device_type,
            username="bogus",
            password="bogus",
        )


def test_telnetfallback_retries_with_telnet_sibling(monkeypatch):
    """An SSH failure for a base platform still falls back to its _telnet sibling."""
    calls = []

    def first_raises_then_ok(*args, **kwargs):
        calls.append(kwargs["device_type"])
        if len(calls) == 1:
            raise NetmikoTimeoutException("TCP connection to device failed.")
        return "telnet-connection"

    monkeypatch.setattr(ssh_dispatcher_module, "ConnectHandler", first_raises_then_ok)

    result = TelnetFallback(
        host="localhost",
        device_type="cisco_ios",
        username="bogus",
        password="bogus",
    )
    assert result == "telnet-connection"
    assert calls == ["cisco_ios", "cisco_ios_telnet"]


def test_connlogonly(caplog):
    log_level = logging.INFO
    log_file = "my_output.log"

    net_connect = ConnLogOnly(log_file=log_file, log_level=log_level, **DEVICE2)
    assert net_connect is None

    assert "ERROR" in caplog.text
    assert caplog.text.count("ERROR") == 1
    assert "was unable to reach the provided host and port" in caplog.text


def test_connunify():
    with pytest.raises(ConnectionException):
        net_connect = ConnUnify(**DEVICE1)
    with pytest.raises(ConnectionException):
        net_connect = ConnUnify(**DEVICE2)  # noqa

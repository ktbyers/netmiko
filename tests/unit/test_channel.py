#!/usr/bin/env python
"""Tests for incremental decoding in channel reads (GH #3915).

A multi-byte character split across two recv() chunks must be preserved
intact instead of being silently dropped or reinterpreted as a different
character. No network connection is required: fake connections return
scripted byte chunks so tests control exact chunk boundaries.
"""

import pytest

from netmiko._telnetlib import telnetlib
from netmiko.channel import SerialChannel, SSHChannel, TelnetChannel


class FakeSSHConn:
    """Scripted paramiko-channel stand-in: one queued chunk per recv()."""

    def __init__(self, chunks):
        self.chunks = list(chunks)

    def recv_ready(self):
        return bool(self.chunks)

    def recv(self, size):
        return self.chunks.pop(0)


class FakeSerialConn:
    """Scripted pyserial stand-in: one queued chunk per read()."""

    def __init__(self, chunks):
        self.chunks = list(chunks)

    @property
    def in_waiting(self):
        return len(self.chunks[0]) if self.chunks else 0

    def read(self, size):
        return self.chunks.pop(0)


class FakeSocket:
    """Scripted socket feeding a real telnetlib.Telnet parser."""

    def __init__(self, chunks):
        self.chunks = list(chunks)

    def recv(self, size):
        if not self.chunks:
            return b""
        return self.chunks.pop(0)

    def sendall(self, data):
        pass

    def fileno(self):
        return -1

    def close(self):
        pass


def make_telnet_channel(chunks, encoding="utf-8"):
    tn = telnetlib.Telnet()
    fake = FakeSocket(chunks)
    tn.sock = fake
    tn.sock_avail = lambda: bool(fake.chunks)  # type: ignore[method-assign]
    return TelnetChannel(conn=tn, encoding=encoding), fake


# GBK examples from GH #3915: each Chinese character is two bytes.
GBK_TEXT = "公积金外联2911-02"


@pytest.mark.parametrize("encoding", ["utf-8", "gbk"])
def test_ssh_split_character_preserved_across_reads(encoding):
    data = GBK_TEXT.encode(encoding)
    # Split inside the second character.
    split = len("公".encode(encoding)) + 1
    channel = SSHChannel(
        conn=FakeSSHConn([data[:split], data[split:]]),
        encoding=encoding,  # type: ignore[arg-type]
    )
    assert channel.read_buffer() == "公"
    assert channel.read_buffer() == GBK_TEXT[1:]


@pytest.mark.parametrize("encoding", ["utf-8", "gbk"])
def test_ssh_byte_at_a_time(encoding):
    data = GBK_TEXT.encode(encoding)
    channel = SSHChannel(
        conn=FakeSSHConn([bytes([b]) for b in data]),
        encoding=encoding,  # type: ignore[arg-type]
    )
    assert channel.read_channel() == GBK_TEXT


def test_ssh_gbk_issue_examples():
    # Chunk ending after the first byte of 积 used to yield 公金.
    data = "公积金".encode("gbk")
    channel = SSHChannel(
        conn=FakeSSHConn([data[:3], data[3:]]),
        encoding="gbk",  # type: ignore[arg-type]
    )
    assert channel.read_channel() == "公积金"
    # Chunk ending after the first byte of 外 used to yield 饬2911-02.
    data = "外联2911-02".encode("gbk")
    channel = SSHChannel(
        conn=FakeSSHConn([data[:1], data[1:]]),
        encoding="gbk",  # type: ignore[arg-type]
    )
    assert channel.read_channel() == "外联2911-02"


def test_ssh_read_channel_drains_past_partial_character():
    # First chunk decodes to "" (half a character); read_channel() must keep
    # draining already-available data instead of returning early.
    data = "积".encode("gbk")
    channel = SSHChannel(
        conn=FakeSSHConn([data[:1], data[1:]]),
        encoding="gbk",  # type: ignore[arg-type]
    )
    assert channel.read_channel() == "积"


def test_ssh_invalid_bytes_still_ignored():
    channel = SSHChannel(
        conn=FakeSSHConn([b"a\xffb", b"c"]),
        encoding="utf-8",  # type: ignore[arg-type]
    )
    assert channel.read_channel() == "abc"


@pytest.mark.parametrize("encoding", ["utf-8", "gbk"])
def test_serial_split_character_preserved(encoding):
    data = GBK_TEXT.encode(encoding)
    split = len("公".encode(encoding)) + 1
    channel = SerialChannel(
        conn=FakeSerialConn([data[:split], data[split:]]),
        encoding=encoding,  # type: ignore[arg-type]
    )
    assert channel.read_channel() == GBK_TEXT


@pytest.mark.parametrize("encoding", ["utf-8", "gbk"])
def test_telnet_split_character_preserved_across_reads(encoding):
    data = GBK_TEXT.encode(encoding)
    split = len("公".encode(encoding)) + 1
    channel, fake = make_telnet_channel([data[:split]], encoding=encoding)
    assert channel.read_channel() == "公"
    fake.chunks.append(data[split:])
    assert channel.read_channel() == GBK_TEXT[1:]

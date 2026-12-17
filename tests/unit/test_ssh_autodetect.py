#!/usr/bin/env python
from unittest.mock import Mock, patch

import pytest

from netmiko.ssh_autodetect import SSH_MAPPER_BASE, SSHDetect


def test_ssh_base_mapper_order():
    "SSH_MAPPER_BASE should be sorted based on the most common command used."
    assert SSH_MAPPER_BASE[0][1]["cmd"] == "show version"


@pytest.mark.parametrize(
    "response, expected",
    [
        (
            "# NAME      VERSION  BUILD-TIME           SIZE\r\n"
            "0 routeros  7.23.5   2026-09-04 05:32:46  13.2MiB",
            "mikrotik_routeros",
        ),
        ("  1   routeros   7.15", "mikrotik_routeros"),
        ("[admin@routeros] > /system package print without-paging", None),
        ("0 routeros-tools  7.23.5", None),
        ("command not found", None),
    ],
)
def test_mikrotik_routeros_autodetect(response, expected):
    detector = SSHDetect.__new__(SSHDetect)
    detector.connection = Mock()
    detector.initial_buffer = ""
    detector.potential_matches = {}
    detector._results_cache = {}
    command = "/system package print without-paging"
    with patch.object(detector, "_send_command") as send_command:
        send_command.side_effect = lambda cmd: response if cmd == command else ""
        assert detector.autodetect() == expected
        send_command.assert_any_call(command)

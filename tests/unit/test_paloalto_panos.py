from unittest.mock import Mock

import pytest

from netmiko.paloalto.paloalto_panos import PaloAltoPanosSSH


@pytest.fixture
def connection():
    with PaloAltoPanosSSH(host="fw", device_type="paloalto_panos", auto_connect=False) as conn:
        conn.config_mode = Mock(return_value="admin@fw#")
        conn.exit_config_mode = Mock(return_value="exit\nadmin@new-fw>")
        conn.write_channel = Mock()
        conn.cleanup = Mock()
        yield conn


@pytest.mark.parametrize(
    "tail",
    [
        pytest.param(
            "\nConfiguration committed successfully\n[edit]\nadmin@new-fw# ", id="delayed"
        ),
        pytest.param("cessfully\n[edit]\nadmin@new-fw# ", id="split-message"),
        pytest.param("fw# ", id="split-prompt"),
        pytest.param("", id="complete"),
    ],
)
def test_commit_collects_output_through_prompt(connection, tail):
    """PAN-OS can send the commit result separately from 100%.

    Preserve the entire result before exiting configuration mode. An extra read
    after a complete prompt would exhaust the simulated channel.
    """
    result = "100%\nConfiguration committed successfully\n[edit]\nadmin@new-fw# "
    chunks = ["commit", result.removesuffix(tail)]
    if tail:
        chunks.append(tail)
    connection.read_channel = Mock(side_effect=chunks)

    output = connection.commit()

    assert output == f"admin@fw#commit{result}exit\nadmin@new-fw>"


def test_commit_requires_success_marker(connection):
    """Progress and a prompt alone do not prove success.

    Keep the device's diagnostic in the exception even when it arrives late.
    """
    connection.read_channel = Mock(side_effect=["commit", "100%", "\nDiagnostic text\nadmin@fw#"])

    with pytest.raises(ValueError, match="Diagnostic text"):
        connection.commit()

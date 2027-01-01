import hashlib
from pathlib import Path

from netmiko.scp_handler import BaseFileTransfer


def test_file_md5_without_newline(tmp_path: Path) -> None:
    content = b"hostname router1"
    test_file = tmp_path / "sample.cfg"
    test_file.write_bytes(content)

    transfer = object.__new__(BaseFileTransfer)
    expected = hashlib.md5(content, usedforsecurity=False).hexdigest()

    assert transfer.file_md5(str(test_file), add_newline=False) == expected


def test_file_md5_with_add_newline(tmp_path: Path) -> None:
    content = b"hostname router1"
    test_file = tmp_path / "sample.cfg"
    test_file.write_bytes(content)

    transfer = object.__new__(BaseFileTransfer)
    expected = hashlib.md5(content + b"\n", usedforsecurity=False).hexdigest()

    assert transfer.file_md5(str(test_file), add_newline=True) == expected


def test_file_md5_with_add_newline_empty_file(tmp_path: Path) -> None:
    test_file = tmp_path / "empty.cfg"
    test_file.write_bytes(b"")

    transfer = object.__new__(BaseFileTransfer)
    expected = hashlib.md5(b"\n", usedforsecurity=False).hexdigest()

    assert transfer.file_md5(str(test_file), add_newline=True) == expected

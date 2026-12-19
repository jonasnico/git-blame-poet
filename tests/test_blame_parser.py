"""Tests for the blame parser."""

import subprocess
from unittest.mock import patch

import pytest

from git_blame_poet.blame_parser import BlameError, parse_blame_text, run_git_blame

SAMPLE_BLAME = """\
a1b2c3d4 (Alice Smith  2025-11-03 14:22:01 +0100  1) def hello():
f5e6d7c8 (Bob Johnson 2026-01-15 09:11:44 +0100  2)     # TODO: fix this hack
a1b2c3d4 (Alice Smith  2025-11-03 14:22:01 +0100  3)     print("hello world")
99887766 (Charlie Dev  2026-03-28 17:45:00 +0100  4)     return 42  # magic number
"""


def test_parse_line_count():
    result = parse_blame_text(SAMPLE_BLAME, "hello.py")
    assert len(result.lines) == 4


def test_parse_authors():
    result = parse_blame_text(SAMPLE_BLAME, "hello.py")
    assert result.authors == ["Alice Smith", "Bob Johnson", "Charlie Dev"]


def test_parse_commit_count():
    result = parse_blame_text(SAMPLE_BLAME, "hello.py")
    assert result.commit_count == 3


def test_parse_content():
    result = parse_blame_text(SAMPLE_BLAME, "hello.py")
    assert result.lines[0].content.strip() == "def hello():"
    assert result.lines[3].content.strip() == "return 42  # magic number"


def test_parse_dates():
    result = parse_blame_text(SAMPLE_BLAME, "hello.py")
    assert result.lines[0].date == "2025-11-03"
    assert result.lines[1].date == "2026-01-15"


def test_summary():
    result = parse_blame_text(SAMPLE_BLAME, "hello.py")
    assert result.summary() == "4 lines, 3 authors, 3 commits"


def test_empty_input():
    result = parse_blame_text("", "empty.py")
    assert len(result.lines) == 0
    assert result.authors == []


def test_parse_renamed_file_and_special_commits():
    blame_text = """\
^a1b2c3d src/old_name.py (Alice (Bot) 2024-01-02 10:00:00 +0000 1) import os
00000000 (Not Committed Yet 2026-05-01 12:30:00 +0200 2) x = 1
"""
    result = parse_blame_text(blame_text, "src/new_name.py")
    assert len(result.lines) == 2
    assert result.lines[0].commit == "^a1b2c3d"
    assert result.lines[0].author == "Alice (Bot)"
    assert result.lines[0].content.strip() == "import os"
    assert result.lines[1].commit == "00000000"
    assert result.lines[1].author == "Not Committed Yet"


def test_run_git_blame_rejects_option_like_revision():
    with pytest.raises(BlameError, match="Invalid git revision"):
        run_git_blame("src/main.py", revision="--output=/tmp/pwn")


def test_run_git_blame_missing_git():
    with patch("subprocess.run", side_effect=FileNotFoundError):
        with pytest.raises(BlameError, match="not installed"):
            run_git_blame("foo.py")


def test_run_git_blame_called_process_error():
    err = subprocess.CalledProcessError(
        128, ["git", "blame"], stderr="fatal: no such path"
    )
    with patch("subprocess.run", side_effect=err):
        with pytest.raises(BlameError, match="no such path"):
            run_git_blame("missing.py")

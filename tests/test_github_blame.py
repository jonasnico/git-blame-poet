"""Tests for GitHub URL blame fetching."""

import io
import json
from unittest.mock import patch

import pytest

from git_blame_poet.blame_parser import BlameError
from git_blame_poet.github_blame import (
    fetch_github_blame,
    is_github_url,
    parse_github_url,
)


def test_is_github_url():
    assert is_github_url("https://github.com/owner/repo/blob/main/app.py")
    assert is_github_url("https://www.github.com/owner/repo/blame/v1/a/b.py")
    assert not is_github_url("src/main.py")
    assert not is_github_url("https://gitlab.com/owner/repo/blob/main/app.py")


def test_parse_github_url_blob_and_blame():
    owner, repo, ref, path = parse_github_url(
        "https://github.com/jonasnico/git-blame-poet/blob/main/src/git_blame_poet/cli.py#L10"
    )
    assert (owner, repo, ref, path) == (
        "jonasnico",
        "git-blame-poet",
        "main",
        "src/git_blame_poet/cli.py",
    )

    owner2, repo2, ref2, path2 = parse_github_url(
        "https://github.com/a/b/blame/v2/dir/my%20file.py"
    )
    assert (owner2, repo2, ref2, path2) == ("a", "b", "v2", "dir/my file.py")


def test_parse_github_url_invalid():
    with pytest.raises(BlameError, match="Invalid GitHub file URL"):
        parse_github_url("https://github.com/owner/repo")
    with pytest.raises(BlameError, match="Invalid GitHub repository"):
        parse_github_url("https://github.com/../repo/blob/main/app.py")
    with pytest.raises(BlameError, match="Invalid file path"):
        parse_github_url("https://github.com/owner/repo/blob/main/..%2Fsecret.py")


def test_fetch_github_blame_graphql_with_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_test")
    gql_response = {
        "data": {
            "repository": {
                "commit": {
                    "blame": {
                        "ranges": [
                            {
                                "startingLine": 1,
                                "endingLine": 2,
                                "commit": {
                                    "oid": "abcdef1234567890",
                                    "authoredDate": "2026-06-01T12:00:00Z",
                                    "author": {"name": "Alice"},
                                },
                            }
                        ]
                    }
                },
                "blob": {"text": "def hi():\n    return 1\n"},
            }
        }
    }

    fake_resp = io.BytesIO(json.dumps(gql_response).encode("utf-8"))
    with patch("urllib.request.urlopen") as mock_open:
        mock_open.return_value.__enter__.return_value = fake_resp
        result = fetch_github_blame("https://github.com/o/r/blob/main/app.py")

    assert result.file_path == "o/r/app.py"
    assert len(result.lines) == 2
    assert result.lines[0].author == "Alice"
    assert result.lines[0].commit == "abcdef12"
    assert result.lines[0].date == "2026-06-01"
    assert result.lines[1].content == "    return 1"


def test_fetch_github_blame_public_rest_fallback(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    commits_payload = [
        {
            "sha": "112233445566",
            "commit": {
                "author": {"name": "Bob", "date": "2026-05-10T08:00:00Z"},
                "message": "Initial commit\n\nDetails",
            },
        }
    ]

    with (
        patch("git_blame_poet.github_blame._resolve_github_token", return_value=None),
        patch(
            "git_blame_poet.github_blame._http_get_json", return_value=commits_payload
        ),
        patch(
            "git_blame_poet.github_blame._http_get_text",
            return_value="print('hello')\n",
        ),
    ):
        result = fetch_github_blame("https://github.com/o/r/blob/main/app.py")

    assert result.source_type == "commits"
    assert len(result.lines) == 1
    assert result.lines[0].author == "Bob"
    assert result.lines[0].commit == "11223344"
    assert result.lines[0].line_number == 0
    assert result.lines[0].content == "Initial commit"
    assert result.file_excerpt == ["print('hello')"]

"""Tests for the CLI entry point."""

from unittest.mock import patch

from click.testing import CliRunner

from git_blame_poet.blame_parser import BlameError
from git_blame_poet.cli import main

SAMPLE_BLAME = "a1b2c3d4 (Alice Smith 2025-11-03 14:22:01 +0100 1) def hello():\n"


def test_version_flag():
    runner = CliRunner()
    result = runner.invoke(main, ["--version"])
    assert result.exit_code == 0
    assert "git-blame-poet" in result.output


def test_list_styles():
    runner = CliRunner()
    result = runner.invoke(main, ["--list-styles"])
    assert result.exit_code == 0
    assert "shakespeare" in result.output
    assert "ramsay" in result.output
    assert "truecrime" in result.output


def test_cli_accepts_custom_style():
    runner = CliRunner()
    with patch("git_blame_poet.cli.dramatize", return_value="Raw!") as mock_dramatize:
        result = runner.invoke(
            main, ["-s", "Gordon Ramsay", "--raw"], input=SAMPLE_BLAME
        )

    assert result.exit_code == 0
    assert result.stdout == "Raw!\n"
    assert mock_dramatize.call_args.kwargs["style"] == "Gordon Ramsay"


def test_raw_stdin_outputs_only_narrative():
    runner = CliRunner()
    with patch("git_blame_poet.cli.dramatize", return_value="Once upon a commit."):
        result = runner.invoke(main, ["--raw"], input=SAMPLE_BLAME)

    assert result.exit_code == 0
    assert result.stdout == "Once upon a commit.\n"


def test_invalid_stdin_writes_error_to_stderr():
    runner = CliRunner()
    result = runner.invoke(main, ["--raw"], input="not valid blame output\n")
    assert result.exit_code == 1
    assert result.stdout == ""
    assert "Could not parse" in result.stderr


def test_blame_error_writes_to_stderr():
    runner = CliRunner()
    with patch(
        "git_blame_poet.cli.run_git_blame", side_effect=BlameError("no such file")
    ):
        result = runner.invoke(main, ["--raw", "missing.py"])

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "no such file" in result.stderr


def test_gemini_invalid_api_key_detected():
    runner = CliRunner()
    with patch(
        "git_blame_poet.cli.dramatize",
        side_effect=RuntimeError("400 INVALID_ARGUMENT: API key not valid."),
    ):
        result = runner.invoke(main, ["-p", "gemini", "--raw"], input=SAMPLE_BLAME)

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "GOOGLE_API_KEY" in result.stderr


def test_ollama_connection_error_shows_setup_hint():
    runner = CliRunner()
    with patch(
        "git_blame_poet.cli.dramatize",
        side_effect=RuntimeError("Connection error."),
    ):
        result = runner.invoke(main, ["-p", "ollama", "--raw"], input=SAMPLE_BLAME)

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "ollama serve" in result.stderr


def test_cli_accepts_github_url():
    from git_blame_poet.blame_parser import BlameLine, BlameResult

    runner = CliRunner()
    fake_blame = BlameResult(
        "o/r/app.py", [BlameLine("a1b2c3d4", "Alice", "2026-01-01", 1, "x = 1")]
    )
    with (
        patch("git_blame_poet.cli.fetch_github_blame", return_value=fake_blame) as m,
        patch("git_blame_poet.cli.dramatize", return_value="Epic tale."),
    ):
        result = runner.invoke(
            main, ["--raw", "https://github.com/o/r/blob/main/app.py"]
        )

    assert result.exit_code == 0
    assert result.stdout == "Epic tale.\n"
    m.assert_called_once()


def test_cli_blocks_private_github_repo_for_cloud_provider():
    from git_blame_poet.blame_parser import BlameLine, BlameResult

    runner = CliRunner()
    fake_blame = BlameResult(
        "o/secret/app.py",
        [BlameLine("a1b2c3d4", "Alice", "2026-01-01", 1, "x = 1")],
        is_private=True,
    )
    with patch("git_blame_poet.cli.fetch_github_blame", return_value=fake_blame):
        blocked = runner.invoke(
            main, ["-p", "openai", "https://github.com/o/secret/blob/main/app.py"]
        )
    assert blocked.exit_code == 1
    assert "--allow-private-cloud" in blocked.output

    with (
        patch("git_blame_poet.cli.fetch_github_blame", return_value=fake_blame),
        patch("git_blame_poet.cli.dramatize", return_value="Allowed."),
    ):
        allowed = runner.invoke(
            main,
            [
                "-p",
                "openai",
                "--allow-private-cloud",
                "--raw",
                "https://github.com/o/secret/blob/main/app.py",
            ],
        )
    assert allowed.exit_code == 0
    assert allowed.stdout == "Allowed.\n"

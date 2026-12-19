"""Tests for the dramatic narrative engine."""

import io
import json
from unittest.mock import patch

import pytest

from git_blame_poet.blame_parser import BlameLine, BlameResult
from git_blame_poet.poet import (
    MAX_LINES_PER_AUTHOR,
    PROVIDERS,
    _format_blame_for_prompt,
    dramatize,
)


def test_format_blame_skips_blank_lines_and_samples_evenly():
    lines = [
        BlameLine(
            "a1b2c3d4", "Alice", "2026-01-01", i, "" if i % 10 == 0 else f"line_{i}"
        )
        for i in range(1, 101)
    ]
    prompt = _format_blame_for_prompt(BlameResult("big.py", lines))

    assert "L1 (2026-01-01, a1b2c3d4): line_1" in prompt
    assert "L99 (2026-01-01, a1b2c3d4): line_99" in prompt
    assert "L10 " not in prompt
    # 90 non-blank lines, MAX_LINES_PER_AUTHOR kept -> 60 omitted
    assert f"... and {90 - MAX_LINES_PER_AUTHOR} more lines" in prompt


def test_format_blame_caps_total_lines_for_many_authors():
    lines = [
        BlameLine(f"c{a:07d}", f"Author {a}", "2026-01-01", a * 10 + i, f"code_{a}_{i}")
        for a in range(50)
        for i in range(10)
    ]
    prompt = _format_blame_for_prompt(BlameResult("crowd.py", lines))
    code_lines = [line for line in prompt.splitlines() if line.startswith("  L")]
    assert len(code_lines) <= 180


def test_dramatize_dispatches_to_gemini_with_default_model():
    blame = BlameResult(
        "a.py", [BlameLine("a1b2c3d4", "Alice", "2026-01-01", 1, "x = 1")]
    )
    with patch(
        "git_blame_poet.poet._call_gemini", return_value="A tragedy."
    ) as mock_call:
        out = dramatize(blame, style="noir", provider="gemini")

    assert out == "A tragedy."
    _, _, model = mock_call.call_args[0]
    assert model == PROVIDERS["gemini"]["default_model"]


def test_dramatize_dispatches_to_openai_with_override_model():
    blame = BlameResult(
        "a.py", [BlameLine("a1b2c3d4", "Alice", "2026-01-01", 1, "x = 1")]
    )
    with patch(
        "git_blame_poet.poet._call_openai", return_value="A mystery."
    ) as mock_call:
        out = dramatize(blame, style="NOIR", provider="OpenAI", model="custom-model")

    assert out == "A mystery."
    _, _, model = mock_call.call_args[0]
    assert model == "custom-model"


def test_dramatize_unknown_provider_raises():
    blame = BlameResult(
        "a.py", [BlameLine("a1b2c3d4", "Alice", "2026-01-01", 1, "x = 1")]
    )
    with pytest.raises(ValueError, match="Unknown provider"):
        dramatize(blame, provider="invalid")


def test_dramatize_custom_style_builds_custom_instruction():
    blame = BlameResult(
        "a.py", [BlameLine("a1b2c3d4", "Alice", "2026-01-01", 1, "x = 1")]
    )
    with patch(
        "git_blame_poet.poet._call_ollama", return_value="Raw! It's raw!"
    ) as mock_call:
        out = dramatize(blame, style="Gordon Ramsay", provider="ollama")

    assert out == "Raw! It's raw!"
    system_prompt = mock_call.call_args[0][0]
    assert "Gordon Ramsay" in system_prompt


def test_dramatize_ollama_uses_local_http(monkeypatch):
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    blame = BlameResult(
        "a.py", [BlameLine("a1b2c3d4", "Alice", "2026-01-01", 1, "x = 1")]
    )
    fake_body = json.dumps(
        {"choices": [{"message": {"content": "Local drama."}}]}
    ).encode("utf-8")
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["payload"] = json.loads(req.data.decode("utf-8"))
        return io.BytesIO(fake_body)

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        out = dramatize(blame, provider="ollama")

    assert out == "Local drama."
    assert captured["url"] == "http://localhost:11434/v1/chat/completions"
    assert captured["payload"]["model"] == "gemma4"
    assert len(captured["payload"]["messages"]) == 2
    assert captured["payload"]["messages"][0]["role"] == "system"
    assert "a.py" in captured["payload"]["messages"][1]["content"]

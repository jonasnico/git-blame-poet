"""The dramatic engine — turns blame data into literary gold."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from git_blame_poet.blame_parser import BlameResult

STYLES = {
    "shakespeare": {
        "label": "Shakespearean Tragedy",
        "instruction": (
            "Write as William Shakespeare in blank verse (2 short stanzas). "
            "Treat authors as tragic rivals and commits as fateful turns."
        ),
    },
    "ramsay": {
        "label": "Gordon Ramsay",
        "instruction": (
            "Write as Gordon Ramsay inspecting a disastrous kitchen (2 short, "
            "explosive paragraphs). Roast the commits, refactors, and code "
            "choices like undercooked dishes."
        ),
    },
    "nature": {
        "label": "Nature Documentary",
        "instruction": (
            "Write as Sir David Attenborough narrating a wildlife documentary "
            "(2 short paragraphs). Observe the authors as curious species in "
            "their native repository with quiet British wonder."
        ),
    },
    "truecrime": {
        "label": "True Crime Podcast",
        "instruction": (
            "Write as a hushed true-crime podcast host (2 short paragraphs) "
            "reconstructing a suspicious timeline from dates, commit hashes, "
            "and edits."
        ),
    },
    "sports": {
        "label": "Sports Commentary",
        "instruction": (
            "Write as an excitable live sports broadcaster (2 short paragraphs) "
            "calling play-by-play as authors ship commits, refactor, and dodge "
            "bugs."
        ),
    },
    "haiku": {
        "label": "Haiku Sequence",
        "instruction": (
            "Write 3 or 4 linked haikus (5-7-5 syllables) chronicling this "
            "file's commit history, authors, and code changes."
        ),
    },
}

DEFAULT_STYLE = "shakespeare"


def resolve_style(style: str) -> tuple[str, str]:
    """Return (display_label, instruction) for a preset key or custom voice."""
    cleaned = style.strip()
    if not cleaned:
        cfg = STYLES[DEFAULT_STYLE]
        return cfg["label"], cfg["instruction"]
    preset = STYLES.get(cleaned.lower())
    if preset is not None:
        return preset["label"], preset["instruction"]
    return f"Custom: {cleaned}", f"Write in the voice and style of: {cleaned}."


MAX_LINES_PER_AUTHOR = 30
MAX_TOTAL_PROMPT_LINES = 180


def _sample_evenly(items: list[str], limit: int) -> list[str]:
    """Select up to `limit` items spread evenly across the list."""
    if len(items) <= limit:
        return items
    if limit <= 1:
        return items[:limit]
    step = (len(items) - 1) / (limit - 1)
    return [items[round(i * step)] for i in range(limit)]


def _format_blame_for_prompt(blame: BlameResult) -> str:
    """Condense blame data into an LLM-friendly summary."""
    lines: list[str] = [f"File: {blame.file_path}", f"Stats: {blame.summary()}", ""]

    # Group non-blank entries by author for a cleaner narrative seed
    is_commits = blame.source_type == "commits"
    by_author: dict[str, list[str]] = {}
    for bl in blame.lines:
        stripped = bl.content.strip()
        if not stripped:
            continue
        entry = (
            f"  Commit {bl.commit[:8]} ({bl.date}): {stripped}"
            if is_commits
            else f"  L{bl.line_number} ({bl.date}, {bl.commit[:8]}): {stripped}"
        )
        by_author.setdefault(bl.author, []).append(entry)

    if not by_author:
        return "\n".join(lines)

    per_author_limit = max(
        1, min(MAX_LINES_PER_AUTHOR, MAX_TOTAL_PROMPT_LINES // len(by_author))
    )

    unit = "commits" if is_commits else "lines"
    for author, contributions in by_author.items():
        lines.append(f"Author: {author}")
        sampled = _sample_evenly(contributions, per_author_limit)
        lines.extend(sampled)
        omitted = len(contributions) - len(sampled)
        if omitted > 0:
            lines.append(f"  ... and {omitted} more {unit}")
        lines.append("")

    if blame.file_excerpt:
        lines.append("Current file excerpt (not attributed per line):")
        for line in blame.file_excerpt:
            lines.append(f"  {line}")
        lines.append("")

    return "\n".join(lines)


PROVIDERS = {
    "ollama": {
        "label": "Ollama (local)",
        "default_model": "gemma4",
        "env_var": "OLLAMA_HOST",
        "setup_hint": (
            "Start Ollama (or run `ollama serve` in another terminal), "
            "then: ollama pull gemma4"
        ),
    },
    "gemini": {
        "label": "Google Gemini",
        "default_model": "gemini-3.8-flash",
        "env_var": "GOOGLE_API_KEY",
        "setup_hint": "export GOOGLE_API_KEY=...",
    },
    "openai": {
        "label": "OpenAI",
        "default_model": "gpt-5.4-mini",
        "env_var": "OPENAI_API_KEY",
        "setup_hint": "export OPENAI_API_KEY=...",
    },
}

DEFAULT_PROVIDER = "ollama"


def _ollama_base_url() -> str:
    """Build the OpenAI-compatible base URL for a local Ollama server."""
    host = os.environ.get("OLLAMA_HOST", "http://localhost:11434").strip()
    if not host.startswith(("http://", "https://")):
        host = f"http://{host}"
    host = host.rstrip("/")
    if not host.endswith("/v1"):
        host = f"{host}/v1"
    return host


def dramatize(
    blame: BlameResult,
    style: str = DEFAULT_STYLE,
    provider: str = DEFAULT_PROVIDER,
    model: str | None = None,
) -> str:
    """Send blame data to an LLM and return a dramatic narrative."""
    normalized_provider = provider.lower()
    if normalized_provider not in PROVIDERS:
        raise ValueError(f"Unknown provider: {provider!r}")

    _, instruction = resolve_style(style)
    system_prompt = (
        f"{instruction}\n\n"
        "Stay completely in character and keep it brief.\n"
        "Weave in the real author names, dates, commit hashes, and "
        "commit messages for comedic drama.\n"
        "Jump straight into the performance and end on a punchy closing line.\n"
    )

    user_prompt = (
        "Turn this git blame history into the requested piece:\n\n"
        f"{_format_blame_for_prompt(blame)}"
    )

    provider_cfg = PROVIDERS[normalized_provider]
    resolved_model = model or provider_cfg["default_model"]

    if normalized_provider == "ollama":
        return _call_ollama(system_prompt, user_prompt, resolved_model)
    if normalized_provider == "gemini":
        return _call_gemini(system_prompt, user_prompt, resolved_model)
    return _call_openai(system_prompt, user_prompt, resolved_model)


def _call_ollama(system_prompt: str, user_prompt: str, model: str) -> str:
    """Call a local Ollama server via its OpenAI-compatible HTTP endpoint."""
    url = f"{_ollama_base_url()}/chat/completions"
    payload = json.dumps(
        {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Ollama HTTP {exc.code}: {body or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Connection error: {exc.reason}") from exc

    choices = data.get("choices") or []
    if not choices:
        return "(The muse was silent.)"
    content = (choices[0].get("message") or {}).get("content")
    return str(content) if content else "(The muse was silent.)"


def _call_openai(
    system_prompt: str,
    user_prompt: str,
    model: str,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
) -> str:
    try:
        from openai import OpenAI
        from openai.types.chat import (
            ChatCompletionSystemMessageParam,
            ChatCompletionUserMessageParam,
        )
    except ImportError as exc:
        raise RuntimeError(
            "OpenAI support requires the optional extra: "
            'pip install "git-blame-poet[openai]"'
        ) from exc

    client = OpenAI(api_key=api_key, base_url=base_url)
    response = client.chat.completions.create(
        model=model,
        messages=[
            ChatCompletionSystemMessageParam(role="system", content=system_prompt),
            ChatCompletionUserMessageParam(role="user", content=user_prompt),
        ],
        max_completion_tokens=4096,
    )
    return response.choices[0].message.content or "(The muse was silent.)"


def _call_gemini(system_prompt: str, user_prompt: str, model: str) -> str:
    try:
        from google import genai
    except ImportError as exc:
        raise RuntimeError(
            "Gemini support requires the optional extra: "
            'pip install "git-blame-poet[gemini]"'
        ) from exc

    client = genai.Client()
    response = client.models.generate_content(
        model=model,
        config=genai.types.GenerateContentConfig(
            system_instruction=system_prompt,
            max_output_tokens=4096,
        ),
        contents=user_prompt,
    )
    return response.text or "(The muse was silent.)"

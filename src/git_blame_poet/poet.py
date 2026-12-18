"""The dramatic engine — turns blame data into literary gold."""

from __future__ import annotations

import os

from git_blame_poet.blame_parser import BlameResult

STYLES = {
    "shakespeare": {
        "label": "🎭 Shakespearean Tragedy",
        "instruction": (
            "You are William Shakespeare. Rewrite this git blame as a dramatic "
            "five-act tragedy in iambic pentameter. Each author is a character in "
            "the play. Commits are plot points. Merge conflicts are betrayals. "
            "Deleted lines are deaths. The CI pipeline is fate itself."
        ),
    },
    "noir": {
        "label": "🕵️ Film Noir Detective",
        "instruction": (
            "You are a hard-boiled 1940s detective narrating a case. Each author "
            "is a suspect. Each commit is a clue. The codebase is a crime scene. "
            "Use moody metaphors about rain, shadows, and broken promises. "
            "The linter warnings are red herrings. The real culprit? Technical debt."
        ),
    },
    "soap": {
        "label": "📺 Soap Opera",
        "instruction": (
            "You are a melodramatic soap opera narrator. Each author is a character "
            "with secret motivations and forbidden desires. Commits are dramatic "
            "reveals. Merge conflicts are love triangles. Reverted commits are "
            "characters returning from the dead. Every refactor is a betrayal."
        ),
    },
    "epic": {
        "label": "⚔️ Epic Fantasy",
        "instruction": (
            "You are a fantasy narrator in the style of Tolkien. Each author is a "
            "warrior or wizard. The codebase is a mystical realm. Commits are quests. "
            "Bug fixes are battles against dark forces. The main branch is the throne. "
            "Feature branches are expeditions into uncharted lands. Deprecation "
            "warnings are ancient prophecies."
        ),
    },
    "nature": {
        "label": "🐧 Nature Documentary",
        "instruction": (
            "You are Sir David Attenborough narrating a nature documentary. Each "
            "author is a different species of developer in their natural habitat. "
            "Commits are mating rituals, territorial displays, or migration patterns. "
            "Code reviews are predator–prey dynamics. The IDE is the ecosystem. "
            "Speak with quiet wonder and British understatement."
        ),
    },
    "horror": {
        "label": "👻 Horror Story",
        "instruction": (
            "You are a horror narrator. The codebase is a haunted house. Each "
            "author unknowingly left behind cursed artifacts (their code). Old "
            "commits whisper from the git log. TODO comments are warnings from "
            "the dead. The legacy code in the basement must never be refactored — "
            "for it holds an ancient evil. The build fails at midnight."
        ),
    },
}

DEFAULT_STYLE = "shakespeare"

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

    # Group non-blank lines by author for a cleaner narrative seed
    by_author: dict[str, list[str]] = {}
    for bl in blame.lines:
        stripped = bl.content.strip()
        if not stripped:
            continue
        by_author.setdefault(bl.author, []).append(
            f"  L{bl.line_number} ({bl.date}, {bl.commit[:8]}): {stripped}"
        )

    if not by_author:
        return "\n".join(lines)

    per_author_limit = max(
        1, min(MAX_LINES_PER_AUTHOR, MAX_TOTAL_PROMPT_LINES // len(by_author))
    )

    for author, contributions in by_author.items():
        lines.append(f"Author: {author}")
        sampled = _sample_evenly(contributions, per_author_limit)
        lines.extend(sampled)
        omitted = len(contributions) - len(sampled)
        if omitted > 0:
            lines.append(f"  ... and {omitted} more lines")
        lines.append("")

    return "\n".join(lines)


PROVIDERS = {
    "openai": {
        "label": "OpenAI",
        "default_model": "gpt-5.4-mini",
        "env_var": "OPENAI_API_KEY",
        "setup_hint": "export OPENAI_API_KEY=...",
    },
    "gemini": {
        "label": "Google Gemini",
        "default_model": "gemini-3.8-flash",
        "env_var": "GOOGLE_API_KEY",
        "setup_hint": "export GOOGLE_API_KEY=...",
    },
    "ollama": {
        "label": "Ollama (local)",
        "default_model": "gemma4",
        "env_var": "OLLAMA_HOST",
        "setup_hint": "ollama serve && ollama pull gemma4",
    },
}

DEFAULT_PROVIDER = "gemini"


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

    style_cfg = STYLES.get(style.lower(), STYLES[DEFAULT_STYLE])
    system_prompt = (
        f"{style_cfg['instruction']}\n\n"
        "Rules:\n"
        "- Keep it under 600 words.\n"
        "- Reference real author names, dates, and commit hashes from the data.\n"
        "- Be funny, creative, and over-the-top dramatic.\n"
        "- Use the actual code content for comedic effect where possible.\n"
        "- End with a moral or dramatic cliffhanger.\n"
    )

    user_prompt = (
        "Here is the git blame data. Turn it into a dramatic narrative:\n\n"
        f"{_format_blame_for_prompt(blame)}"
    )

    provider_cfg = PROVIDERS[normalized_provider]
    resolved_model = model or provider_cfg["default_model"]

    if normalized_provider == "gemini":
        return _call_gemini(system_prompt, user_prompt, resolved_model)
    if normalized_provider == "ollama":
        return _call_openai(
            system_prompt,
            user_prompt,
            resolved_model,
            api_key="ollama",
            base_url=_ollama_base_url(),
        )
    return _call_openai(system_prompt, user_prompt, resolved_model)


def _call_openai(
    system_prompt: str,
    user_prompt: str,
    model: str,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
) -> str:
    from openai import OpenAI
    from openai.types.chat import (
        ChatCompletionSystemMessageParam,
        ChatCompletionUserMessageParam,
    )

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
    from google import genai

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

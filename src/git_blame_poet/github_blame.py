"""Fetch blame data from a GitHub file URL (GraphQL with token, or public REST)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from git_blame_poet.blame_parser import BlameError, BlameLine, BlameResult

_GITHUB_IDENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_MAX_HTTP_BYTES = 2 * 1024 * 1024  # 2 MiB cap for raw files / API responses

_GRAPHQL_QUERY = """
query($owner: String!, $repo: String!, $ref: String!, $path: String!, $expr: String!) {
  repository(owner: $owner, name: $repo) {
    isPrivate
    commit: object(expression: $ref) {
      ... on Commit {
        blame(path: $path) {
          ranges {
            startingLine
            endingLine
            commit {
              oid
              authoredDate
              author {
                name
              }
            }
          }
        }
      }
    }
    blob: object(expression: $expr) {
      ... on Blob {
        text
      }
    }
  }
}
"""


def is_github_url(value: str) -> bool:
    """Return True if the string looks like a GitHub file URL."""
    parsed = urllib.parse.urlparse(value)
    return parsed.scheme in ("http", "https") and parsed.netloc.lower() in (
        "github.com",
        "www.github.com",
    )


def parse_github_url(url: str) -> tuple[str, str, str, str]:
    """Parse a GitHub blob/blame URL into (owner, repo, ref, file_path)."""
    parsed = urllib.parse.urlparse(url)
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 5 or parts[2] not in ("blob", "blame"):
        raise BlameError(
            "Invalid GitHub file URL. Expected format: "
            "https://github.com/<owner>/<repo>/blob/<ref>/<path>"
        )
    owner, repo, _, ref = parts[:4]
    if (
        not _GITHUB_IDENT_RE.match(owner)
        or not _GITHUB_IDENT_RE.match(repo)
        or owner in (".", "..")
        or repo in (".", "..")
    ):
        raise BlameError("Invalid GitHub repository owner or name.")
    raw_segments = [urllib.parse.unquote(seg) for seg in parts[4:]]
    if any(seg in ("", ".", "..") or "/" in seg or "\\" in seg for seg in raw_segments):
        raise BlameError("Invalid file path in GitHub URL.")
    file_path = "/".join(raw_segments)
    return owner, repo, ref, file_path


def _resolve_github_token() -> str | None:
    """Return GITHUB_TOKEN or `gh auth token` if available, else None."""
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        return token
    try:
        proc = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            check=True,
        )
        token = proc.stdout.strip()
        return token or None
    except (FileNotFoundError, subprocess.CalledProcessError):
        return None


def _http_get_json(url: str, headers: dict[str, str]) -> Any:
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read(_MAX_HTTP_BYTES).decode("utf-8"))


def _http_get_text(url: str, headers: dict[str, str]) -> str:
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return str(resp.read(_MAX_HTTP_BYTES).decode("utf-8", errors="replace"))


def _fetch_via_graphql(
    owner: str, repo: str, ref: str, file_path: str, token: str
) -> BlameResult:
    payload = json.dumps(
        {
            "query": _GRAPHQL_QUERY,
            "variables": {
                "owner": owner,
                "repo": repo,
                "ref": ref,
                "path": file_path,
                "expr": f"{ref}:{file_path}",
            },
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "git-blame-poet",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        body = json.loads(resp.read(_MAX_HTTP_BYTES).decode("utf-8"))

    if body.get("errors"):
        msg = body["errors"][0].get("message", "GraphQL query failed")
        raise BlameError(f"GitHub GraphQL error: {msg}")

    repo_data = (body.get("data") or {}).get("repository") or {}
    ranges = (((repo_data.get("commit") or {}).get("blame") or {}).get("ranges")) or []
    blob_text = (repo_data.get("blob") or {}).get("text") or ""
    if not ranges:
        raise BlameError(f"No blame data found for {owner}/{repo}@{ref}:{file_path}")

    source_lines = blob_text.splitlines()
    result = BlameResult(
        file_path=f"{owner}/{repo}/{file_path}",
        is_private=bool(repo_data.get("isPrivate", False)),
    )
    for r in ranges:
        commit = r.get("commit") or {}
        oid = str(commit.get("oid") or "00000000")
        date = str(commit.get("authoredDate") or "1970-01-01")[:10]
        author = str((commit.get("author") or {}).get("name") or "Unknown")
        start = int(r["startingLine"])
        end = int(r["endingLine"])
        for lineno in range(start, end + 1):
            content = (
                source_lines[lineno - 1] if 1 <= lineno <= len(source_lines) else ""
            )
            result.lines.append(
                BlameLine(
                    commit=oid[:8],
                    author=author,
                    date=date,
                    line_number=lineno,
                    content=content,
                )
            )
    return result


def _fetch_via_public_rest(
    owner: str, repo: str, ref: str, file_path: str
) -> BlameResult:
    """Fallback using public GitHub REST commits + raw file (no token required)."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "git-blame-poet",
    }
    encoded_path = urllib.parse.quote(file_path)
    encoded_ref = urllib.parse.quote(ref, safe="")
    commits_url = (
        f"https://api.github.com/repos/{owner}/{repo}/commits"
        f"?path={encoded_path}&sha={encoded_ref}&per_page=30"
    )
    raw_url = (
        f"https://raw.githubusercontent.com/{owner}/{repo}/{encoded_ref}/{encoded_path}"
    )

    commits = _http_get_json(commits_url, headers)
    if not commits:
        raise BlameError(f"No commits found for {owner}/{repo}@{ref}:{file_path}")

    raw_text = _http_get_text(raw_url, {"User-Agent": "git-blame-poet"})
    excerpt = [line.strip() for line in raw_text.splitlines() if line.strip()][:15]

    result = BlameResult(
        file_path=f"{owner}/{repo}/{file_path}",
        source_type="commits",
        file_excerpt=excerpt,
    )
    for entry in commits:
        sha = str(entry.get("sha") or "00000000")[:8]
        commit_info = entry.get("commit") or {}
        author_info = commit_info.get("author") or {}
        author = str(author_info.get("name") or "Unknown")
        date = str(author_info.get("date") or "1970-01-01")[:10]
        message = str(commit_info.get("message") or "").splitlines()[0]
        result.lines.append(
            BlameLine(
                commit=sha,
                author=author,
                date=date,
                line_number=0,
                content=message or "(no commit message)",
            )
        )
    return result


def fetch_github_blame(url: str, revision: str | None = None) -> BlameResult:
    """Fetch blame or commit-history data for a GitHub file URL."""
    owner, repo, ref, file_path = parse_github_url(url)
    target_ref = revision or ref
    token = _resolve_github_token()

    if token:
        try:
            return _fetch_via_graphql(owner, repo, target_ref, file_path, token)
        except (BlameError, urllib.error.URLError):
            # Fall back to public REST if GraphQL fails (e.g. token lacks scope)
            pass

    try:
        return _fetch_via_public_rest(owner, repo, target_ref, file_path)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise BlameError(
                f"GitHub file not found: {owner}/{repo}@{target_ref}:{file_path}. "
                "If the branch name contains '/', use a commit SHA URL instead."
            ) from exc
        if exc.code == 403:
            raise BlameError(
                "GitHub API rate limit reached or repo is private. "
                "Log in with `gh auth login` or set GITHUB_TOKEN."
            ) from exc
        raise BlameError(f"GitHub API error (HTTP {exc.code}): {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise BlameError(f"Could not reach GitHub: {exc.reason}") from exc

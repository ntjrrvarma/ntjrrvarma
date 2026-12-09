#!/usr/bin/env python3
"""Update README.md with dynamic years of experience (from Dec 3, 2018)
and latest public repository commits."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

USERNAME = "ntjrrvarma"
PROFILE_REPO = f"{USERNAME}/{USERNAME}"
CAREER_START = date(2018, 12, 3)
MAX_COMMITS = 4
README_PATH = Path(__file__).resolve().parent.parent / "README.md"


def calc_years_experience(today: date | None = None) -> int:
    now = today or datetime.now(timezone.utc).date()
    years = now.year - CAREER_START.year
    if (now.month, now.day) < (CAREER_START.month, CAREER_START.day):
        years -= 1
    return max(years, 0)


def gh_get(url: str) -> object:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "ntjrrvarma-profile-updater",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


NOISE_PREFIXES = ("chore:", "chore(", "merge ", "style:", "ci:")
NOISE_SUBSTRINGS = (".agents", "ai_ecosystem_playbook", "readme.md")


def is_signal_commit(msg: str) -> bool:
    low = msg.lower().strip()
    if not low:
        return False
    if any(low.startswith(p) for p in NOISE_PREFIXES):
        return False
    if any(s in low for s in NOISE_SUBSTRINGS):
        return False
    return True


def clean_message(msg: str, limit: int = 72) -> str:
    first_line = msg.splitlines()[0].strip()
    first_line = first_line.replace("|", "\\|").replace("`", "'")
    if len(first_line) > limit:
        first_line = first_line[: limit - 1].rstrip() + "…"
    return first_line


def fetch_recent_public_commits(limit: int = MAX_COMMITS) -> list[dict[str, str]]:
    commits: list[dict[str, str]] = []
    seen_shas: set[str] = set()

    # 1. Try recent public PushEvents first
    try:
        events = gh_get(f"https://api.github.com/users/{USERNAME}/events/public?per_page=50")
        if isinstance(events, list):
            for ev in events:
                if ev.get("type") != "PushEvent":
                    continue
                repo_full = ev.get("repo", {}).get("name", "")
                if not repo_full or repo_full.lower() == PROFILE_REPO.lower():
                    continue
                created = (ev.get("created_at") or "")[:10]
                payload_commits = ev.get("payload", {}).get("commits") or []
                for c in reversed(payload_commits):
                    sha = c.get("sha", "")
                    msg = clean_message(c.get("message", ""))
                    if not sha or not is_signal_commit(msg) or sha in seen_shas:
                        continue
                    seen_shas.add(sha)
                    commits.append(
                        {
                            "repo": repo_full.split("/")[-1],
                            "repo_full": repo_full,
                            "sha": sha[:7],
                            "url": f"https://github.com/{repo_full}/commit/{sha}",
                            "message": msg,
                            "date": created,
                        }
                    )
                    if len(commits) >= limit:
                        return commits
    except (urllib.error.URLError, TimeoutError, ValueError):
        pass

    # 2. Fallback: pull latest commit from most recently pushed public repos
    if len(commits) < limit:
        try:
            repos = gh_get(
                f"https://api.github.com/users/{USERNAME}/repos?type=owner&sort=pushed&per_page=15"
            )
            if isinstance(repos, list):
                for r in repos:
                    if r.get("fork") or r.get("private"):
                        continue
                    repo_full = r.get("full_name", "")
                    if not repo_full or repo_full.lower() == PROFILE_REPO.lower():
                        continue
                    try:
                        repo_commits = gh_get(
                            f"https://api.github.com/repos/{repo_full}/commits?per_page=10"
                        )
                    except (urllib.error.URLError, TimeoutError, ValueError):
                        continue
                    if not isinstance(repo_commits, list):
                        continue
                    for rc in repo_commits:
                        sha = rc.get("sha", "")
                        if not sha or sha in seen_shas:
                            continue
                        commit_obj = rc.get("commit", {})
                        msg = clean_message(commit_obj.get("message", ""))
                        if not is_signal_commit(msg):
                            continue
                        dt = (
                            commit_obj.get("author", {}).get("date")
                            or commit_obj.get("committer", {}).get("date")
                            or ""
                        )[:10]
                        seen_shas.add(sha)
                        commits.append(
                            {
                                "repo": r["name"],
                                "repo_full": repo_full,
                                "sha": sha[:7],
                                "url": rc.get("html_url")
                                or f"https://github.com/{repo_full}/commit/{sha}",
                                "message": msg,
                                "date": dt,
                            }
                        )
                        break
                    if len(commits) >= limit:
                        break
        except (urllib.error.URLError, TimeoutError, ValueError):
            pass

    commits.sort(key=lambda x: x["date"], reverse=True)
    return commits[:limit]


def render_commits_table(commits: list[dict[str, str]]) -> str:
    if not commits:
        return "_No recent public commits found._"
    lines = [
        "| Repo | Commit | Date |",
        "| :--- | :--- | :---: |",
    ]
    for c in commits:
        repo_link = f"[`{c['repo']}`](https://github.com/{c['repo_full']})"
        commit_link = f"{c['message']} ([`{c['sha']}`]({c['url']}))"
        lines.append(f"| {repo_link} | {commit_link} | `{c['date']}` |")
    return "\n".join(lines)


def replace_block(content: str, tag: str, replacement: str, inline: bool = False) -> str:
    start = f"<!-- {tag}:START -->"
    end = f"<!-- {tag}:END -->"
    pattern = re.compile(rf"{re.escape(start)}.*?{re.escape(end)}", re.DOTALL)
    if inline:
        new_block = f"{start}{replacement}{end}"
    else:
        new_block = f"{start}\n{replacement}\n{end}"
    updated, count = pattern.subn(new_block, content)
    if count == 0:
        raise RuntimeError(f"Missing marker pair for {tag} in README.md")
    return updated


def main() -> None:
    readme = README_PATH.read_text(encoding="utf-8")
    years = calc_years_experience()
    commits = fetch_recent_public_commits()

    readme = replace_block(readme, "YEARS_EXP", f"{years}+ years", inline=True)
    readme = replace_block(readme, "RECENT_COMMITS", render_commits_table(commits), inline=False)

    README_PATH.write_text(readme, encoding="utf-8")
    print(f"Updated README.md: {years}+ years, {len(commits)} recent public commits.")


if __name__ == "__main__":
    main()

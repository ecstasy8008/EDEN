#!/usr/bin/env python3
"""Fetch recent GitHub updates for watched genres and write latest.md / data/latest.json.

Uses only the GitHub REST API. Authentication: GITHUB_TOKEN env var
(provided automatically by GitHub Actions). No secrets are stored in output.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
UTC = timezone.utc
ROOT = Path(__file__).resolve().parent.parent
WINDOW_HOURS = 48
API = "https://api.github.com"

GENRES = [
    {
        "name": "1. PS5 ELF・自作ユーティリティ",
        "repos": [
            "lucaszhongsj/ps5-payloads-atlas",
            "itsPLK/ps5-payloads-mirror",
            "windystrife/ps5-vicefx",
            "ps5-payload-dev/elfldr",
        ],
        "searches": [
            ("ps5 payload", "ps5 payload"),
            ("ps5 elf", "ps5 elf"),
        ],
        "topics": [],
    },
    {
        "name": "2. エミュレータ関連",
        "repos": ["PCSX2/pcsx2", "shadps4-emu/shadPS4"],
        "searches": [],
        "topics": [],
    },
    {
        "name": "3. Muse関連（Meta AI）",
        "repos": [],
        "searches": [],
        "topics": ["muse-ai"],
    },
    {
        "name": "4. Android / 自作・ツール関連",
        "repos": [],
        "searches": [],
        "topics": ["android-emulator"],
    },
]

errors = []


def now_jst():
    return datetime.now(JST)


def fmt_jst(iso):
    if not iso:
        return "-"
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return dt.astimezone(JST).strftime("%Y-%m-%d %H:%M JST")
    except Exception:
        return iso


def parse_iso(iso):
    if not iso:
        return None
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except Exception:
        return None


def api_get(path, params=None):
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "github-watch-feed",
    }
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for attempt in range(3):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            # Rate-limit handling: respect Retry-After / reset, then retry.
            if e.code in (403, 429) and attempt < 2:
                retry = e.headers.get("Retry-After")
                reset = e.headers.get("X-RateLimit-Reset")
                wait = 5
                if retry and retry.isdigit():
                    wait = min(int(retry), 60)
                elif reset and reset.isdigit():
                    wait = max(1, min(int(reset) - int(time.time()), 60))
                time.sleep(wait)
                continue
            raise
    raise RuntimeError("unreachable")


def safe(label, fn):
    try:
        return fn()
    except Exception as e:  # keep whole feed alive on partial failure
        errors.append(f"{label}: {type(e).__name__}: {e}")
        return None


def short(text, limit=160):
    if not text:
        return ""
    text = " ".join(str(text).split())
    return text[:limit] + ("…" if len(text) > limit else "")


def repo_updates(full_name, since):
    """Releases, latest commits, notable PRs within window for one repo."""
    items = []

    def releases():
        data = api_get(f"/repos/{full_name}/releases", {"per_page": 5})
        for r in data or []:
            dt = parse_iso(r.get("published_at") or r.get("created_at"))
            if dt and dt >= since:
                items.append({
                    "kind": "release",
                    "repo": full_name,
                    "title": r.get("name") or r.get("tag_name") or "(release)",
                    "version": r.get("tag_name") or "",
                    "updated_at": r.get("published_at") or r.get("created_at"),
                    "summary": short(r.get("body") or ""),
                    "url": r.get("html_url") or f"https://github.com/{full_name}/releases",
                })
    safe(f"{full_name} releases", releases)

    def commits():
        data = api_get(f"/repos/{full_name}/commits", {"per_page": 5})
        for c in data or []:
            commit = c.get("commit") or {}
            author = commit.get("author") or {}
            dt = parse_iso(author.get("date"))
            if dt and dt >= since:
                msg = (commit.get("message") or "").splitlines()[0] if commit.get("message") else ""
                items.append({
                    "kind": "commit",
                    "repo": full_name,
                    "title": short(msg, 120),
                    "version": (c.get("sha") or "")[:7],
                    "updated_at": author.get("date"),
                    "summary": "",
                    "url": c.get("html_url") or f"https://github.com/{full_name}",
                })
    safe(f"{full_name} commits", commits)

    def prs():
        data = api_get(f"/repos/{full_name}/pulls",
                       {"state": "all", "sort": "updated", "direction": "desc", "per_page": 10})
        for p in data or []:
            dt = parse_iso(p.get("updated_at"))
            if dt and dt >= since:
                items.append({
                    "kind": "pr",
                    "repo": full_name,
                    "title": short(p.get("title") or "", 120),
                    "version": f"#{p.get('number')}",
                    "updated_at": p.get("updated_at"),
                    "summary": f"state: {p.get('state')}" + (" (merged)" if p.get("merged_at") else ""),
                    "url": p.get("html_url") or f"https://github.com/{full_name}/pulls",
                })
    safe(f"{full_name} pull requests", prs)

    # De-duplicate and sort newest first; cap per repo to keep feed readable.
    seen, uniq = set(), []
    for it in sorted(items, key=lambda x: x.get("updated_at") or "", reverse=True):
        key = (it["kind"], it["url"])
        if key not in seen:
            seen.add(key)
            uniq.append(it)
    return uniq[:12]


def search_repos(query, since, label):
    """Recently updated repositories matching a search query / topic."""
    since_date = since.astimezone(UTC).strftime("%Y-%m-%d")
    q = f"{query} pushed:>={since_date}"
    data = safe(f"search {label}",
                lambda: api_get("/search/repositories",
                                {"q": q, "sort": "updated", "order": "desc", "per_page": 10}))
    items = []
    for r in (data or {}).get("items", []):
        dt = parse_iso(r.get("pushed_at"))
        if dt and dt >= since:
            items.append({
                "kind": "repo",
                "repo": r.get("full_name") or "",
                "title": short(r.get("description") or "", 140),
                "version": f"★{r.get('stargazers_count', 0)}",
                "updated_at": r.get("pushed_at"),
                "summary": f"language: {r.get('language') or '-'}",
                "url": r.get("html_url") or "",
            })
    return items


def load_previous():
    path = ROOT / "data" / "latest.json"
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        errors.append(f"previous snapshot: {e}")
    return None


def item_key(it):
    return f"{it.get('kind')}|{it.get('repo')}|{it.get('version')}|{it.get('url')}"


def main():
    generated = now_jst()
    since = datetime.now(UTC) - timedelta(hours=WINDOW_HOURS)
    previous = load_previous()
    prev_keys = set()
    if previous:
        for g in previous.get("genres", []):
            for it in g.get("items", []):
                prev_keys.add(item_key(it))

    genres_out = []
    for genre in GENRES:
        items = []
        for repo in genre["repos"]:
            items.extend(repo_updates(repo, since))
        for label, query in genre["searches"]:
            items.extend(search_repos(query, since, label))
        for topic in genre["topics"]:
            items.extend(search_repos(f"topic:{topic}", since, f"topic:{topic}"))
        # De-duplicate across sources, newest first.
        seen, uniq = set(), []
        for it in sorted(items, key=lambda x: x.get("updated_at") or "", reverse=True):
            k = item_key(it)
            if k not in seen:
                seen.add(k)
                uniq.append(it)
        genres_out.append({"name": genre["name"], "items": uniq[:40]})

    new_items = [it for g in genres_out for it in g["items"] if item_key(it) not in prev_keys]

    snapshot = {
        "generated_at_jst": generated.strftime("%Y-%m-%d %H:%M JST"),
        "window_hours": WINDOW_HOURS,
        "genres": genres_out,
        "errors": errors,
    }

    lines = []
    lines.append("# GitHub Watch Feed — 最新動向")
    lines.append("")
    lines.append(f"- 生成日時: {generated.strftime('%Y-%m-%d %H:%M JST')}")
    lines.append(f"- 対象期間: 直近{WINDOW_HOURS}時間")
    lines.append("- 更新: GitHub Actions が6時間ごとに自動実行")
    lines.append("")
    kind_label = {"release": "Release", "commit": "Commit", "pr": "PR", "repo": "Repo"}
    for g in genres_out:
        lines.append(f"## {g['name']}")
        lines.append("")
        if not g["items"]:
            lines.append("（直近の更新なし）")
            lines.append("")
            continue
        for it in g["items"]:
            ver = f" {it['version']}" if it.get("version") else ""
            lines.append(f"- [{fmt_jst(it.get('updated_at'))}] **{it['repo']}**"
                         f"（{kind_label.get(it['kind'], it['kind'])}{ver}）"
                         f" {it['title']}")
            if it.get("summary"):
                lines.append(f"  - {it['summary']}")
            lines.append(f"  - {it['url']}")
        lines.append("")

    lines.append("## 前回からの主な変化（差分サマリー）")
    lines.append("")
    if previous is None:
        lines.append("- 初回生成のため差分なし（次回から新規項目を表示）")
    elif not new_items:
        lines.append("- 前回スナップショットから新規項目なし")
    else:
        for it in new_items[:30]:
            lines.append(f"- 新規: **{it['repo']}**（{kind_label.get(it['kind'], it['kind'])}"
                         f"{' ' + it['version'] if it.get('version') else ''}）{it['title']} — {it['url']}")
    lines.append("")

    lines.append("## ログ（取得エラー）")
    lines.append("")
    if errors:
        for e in errors:
            lines.append(f"- {e}")
    else:
        lines.append("- エラーなし")
    lines.append("")

    (ROOT / "data").mkdir(parents=True, exist_ok=True)
    (ROOT / "latest.md").write_text("\n".join(lines), encoding="utf-8")
    (ROOT / "data" / "latest.json").write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"generated {generated.isoformat()} items="
          f"{sum(len(g['items']) for g in genres_out)} errors={len(errors)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

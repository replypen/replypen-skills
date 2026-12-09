#!/usr/bin/env python3
"""Review ReplyPen chat website edits with progressive disclosure: PRs -> one session -> one run's steps.

  site_chat_runs.py prs     --project P [--tenant T ...] [--days 30]   # every chat-made PR, outcome, timings
  site_chat_runs.py session --project P <session-id>                   # the turns of one conversation
  site_chat_runs.py steps   --project P <run-id> [--all]               # one run: failed steps, doc reads, slow calls

PR-first on purpose: `rp run sessions` can miss a conversation, a chat PR's branch never does
(`<prefix>/<run_id>`). Outcome lives on GitHub (MERGED = published, CLOSED = declined, OPEN = nobody
decided). Needs `rp` (logged in) and `gh`. Stdlib only. Debug traces hold share tokens: they land in a
0700 directory (--debug-dir) and this script never prints a `?t=` link.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

RUN_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
TOKEN = re.compile(r"([?&])t=[^&\s\"]+")
REVIEW_MARK = "website preview review round"


def sh(cmd: list[str]) -> str:
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:4])}…: {out.stderr.strip()[:300]}")
    return out.stdout


def rp(project: str, *args: str, tenant: str | None = None) -> object:
    cmd = ["rp", "--project", project, *(["--tenant", tenant] if tenant else []), *args, "-o", "json", "--raw-output"]
    return json.loads(sh(cmd))


def ts(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


def mins(a: datetime | None, b: datetime | None) -> str:
    return f"{(b - a).total_seconds() / 60:.0f}m" if a and b else "-"


def clean(text: str) -> str:
    return TOKEN.sub(r"\1t=…", text)


def website_repos(project: str, tenants: list[str]) -> list[tuple[str | None, dict]]:
    """(tenant, repo) for every role=website mirror; no --tenant = the project and all its tenants."""
    if not tenants:
        tenants = [t["slug"] for t in rp(project, "project", "tenant", "ls")]
        scopes: list[str | None] = [None, *tenants]
    else:
        scopes = list(tenants)
    found = []
    for tenant in scopes:
        try:
            repos = rp(project, "project", "repo", "ls", *([] if tenant else ["--scope", "project"]), tenant=tenant)
        except RuntimeError:
            continue
        found += [(tenant, r) for r in repos if r.get("role") == "website" and r.get("git_url")]
    return found


def gh_slug(git_url: str) -> str:
    return re.sub(r"(\.git)?$", "", git_url.split("github.com", 1)[1].lstrip(":/"))


def cmd_prs(a: argparse.Namespace) -> None:
    since = datetime.now(timezone.utc) - timedelta(days=a.days)
    rows, agent_s, to_decision = [], [], []
    for tenant, repo in website_repos(a.project, a.tenant):
        slug = gh_slug(repo["git_url"])
        prs = json.loads(sh(["gh", "pr", "list", "-R", slug, "--state", "all", "--limit", "200", "--json",
                             "number,headRefName,state,createdAt,mergedAt,closedAt,title"]))
        for pr in prs:
            m = RUN_ID.search(pr["headRefName"])
            if not m or ts(pr["createdAt"]) < since:
                continue
            run = rp(a.project, "run", "show", m.group(0))
            run = run.get("run", run)
            started, decided = ts(run.get("created_at")), ts(pr["mergedAt"] or pr["closedAt"])
            agent_s.append(int(run.get("duration_ms") or 0) / 1000)
            if decided:
                to_decision.append((decided - started).total_seconds() / 60)
            rows.append((pr["createdAt"][:16], tenant or "-", slug.split("/")[-1], pr["number"], pr["state"],
                         f"{agent_s[-1]:.0f}s", mins(started, decided), run["run_id"][:8],
                         (run.get("session_id") or "")[:8], pr["title"][:60]))
    rows.sort()
    print("| created | tenant | repo | PR | state | agent | ask→decision | run | session | title |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        print("| " + " | ".join(str(x) for x in r) + " |")
    states = {s: sum(r[4] == s for r in rows) for s in ("MERGED", "CLOSED", "OPEN")}
    print(f"\n{len(rows)} chat PRs since {since:%Y-%m-%d}: {states}")
    if agent_s:
        print(f"agent run median {statistics.median(agent_s):.0f}s, worst {max(agent_s):.0f}s")
    if to_decision:
        print(f"ask→decision median {statistics.median(to_decision):.0f}m, worst {max(to_decision):.0f}m")
    print("Look next at: OPEN (orphans), CLOSED (why declined), the slowest agent runs, sessions with >1 PR.")


def cmd_session(a: argparse.Namespace) -> None:
    runs = rp(a.project, "run", "list", "--session", a.session)
    runs = sorted(runs.get("runs", runs), key=lambda r: r["created_at"])
    prev = None
    print("| at | run | kind | agent | gap | outcome |")
    print("|---|---|---|---|---|---|")
    for r in runs:
        at = ts(r["created_at"])
        question = ""
        if a.questions:
            trace = debug_events(a, r["run_id"])
            question = next((e.get("question", "") for e in trace if e.get("type") == "run"), "")
        kind = "review" if REVIEW_MARK in question else ("ask" if a.questions else "?")
        print(f"| {r['created_at'][11:19]} | {r['run_id'][:8]} | {kind} | {int(r.get('duration_ms') or 0) / 1000:.0f}s "
              f"| {mins(prev, at)} | {r.get('outcome', '')} |")
        if a.questions and kind == "ask":
            print(f"|  |  | ↳ {clean(question)[:140]!r} |  |  |  |")
        prev = ts(r.get("finished_at")) or at
    print(f"\n{len(runs)} turns. Drill into one: steps --project {a.project} <run-id>")


def debug_events(a: argparse.Namespace, run_id: str) -> list[dict]:
    out = Path(a.debug_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    os.chmod(out, 0o700)
    files = sorted((out / ".replypen" / "debug").glob(f"{run_id[:8]}-*.jsonl"))
    if not files:
        subprocess.run(["rp", "--project", a.project, "run", "debug", run_id], cwd=out, capture_output=True, text=True)
        files = sorted((out / ".replypen" / "debug").glob(f"{run_id[:8]}-*.jsonl"))
    if not files:
        raise SystemExit(f"no debug trace for {run_id} (rp run debug failed)")
    events = []
    for line in files[-1].read_text(errors="replace").splitlines():
        try:
            events.append(json.loads(line, strict=False))
        except json.JSONDecodeError:
            continue
    return events


def cmd_steps(a: argparse.Namespace) -> None:
    events = debug_events(a, a.run)
    run = next((e for e in events if e.get("type") == "run"), {})
    print(f"run {a.run[:8]}  {run.get('created_at', '')} → {run.get('finished_at', '')}")
    print(f"ask: {clean(str(run.get('question', '')))[:300]!r}\n")
    steps = [e for e in events if e.get("type") != "run" and isinstance(e.get("seq"), int) and 0 < e["seq"] < 3_000_000]
    doc_s = fail = 0.0
    prev = ts(run.get("created_at"))
    for e in steps:
        args = e.get("args") or {}
        cmd = clean(str(e.get("command") or args.get("command") or "")).split("\n", 1)[0]
        at = ts(e.get("at")) or prev
        gap = (at - prev).total_seconds() if at and prev else 0.0  # model thinking + this call, wall clock
        prev = at
        doc = "/skills/" in cmd and re.search(r"\b(cat|sed|head|less)\b", cmd)
        doc_s += gap if doc else 0
        bad = e.get("exit_code") not in (0, None) or e.get("status") not in ("ok", None)
        fail += bad
        if a.all or bad or e.get("label") == "respond" or gap > 15:
            flag = "FAIL" if bad else ("doc " if doc else "    ")
            print(f"{flag} #{e['seq']:<3} +{gap:>4.0f}s {e.get('label', ''):<10} {cmd[:140]}")
            if e.get("label") == "respond":
                print("      respond:", {k: v for k, v in args.items() if k.startswith("has_website") or v is True})
            if bad:
                print("      stderr:", clean(str(e.get("stderr") or e.get("stdout") or ""))[:300].replace("\n", " ⏎ "))
    total = (ts(run.get("finished_at")) - ts(run.get("created_at"))).total_seconds() if run.get("finished_at") else 0
    print(f"\n{len(steps)} steps, {fail:.0f} failed, {total:.0f}s wall, {doc_s:.0f}s of it reading /skills docs"
          f" ({'--all shows every step' if not a.all else 'all shown'}).")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--debug-dir", default="~/.cache/site-chat-runs", help="where rp run debug traces go (0700)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("prs")
    s.add_argument("--project", required=True)
    s.add_argument("--tenant", action="append", default=[])
    s.add_argument("--days", type=int, default=30)
    s = sub.add_parser("session")
    s.add_argument("--project", required=True)
    s.add_argument("session")
    s.add_argument("--questions", action="store_true", help="fetch each turn's ask (one rp run debug per turn)")
    s = sub.add_parser("steps")
    s.add_argument("--project", required=True)
    s.add_argument("run")
    s.add_argument("--all", action="store_true")
    a = p.parse_args()
    {"prs": cmd_prs, "session": cmd_session, "steps": cmd_steps}[a.cmd](a)


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        sys.exit(str(exc))

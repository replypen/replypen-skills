# Reviewing ReplyPen chat site edits (maintenance)

For the operator who keeps the chat website agent fast and right, not for the site edit itself. Run it
monthly, or when someone says "the chat was slow / did the wrong thing". Script: [`site_chat_runs.py`](../scripts/site_chat_runs.py)
(needs `rp` logged in with access to the project, and `gh`). Read top-down and stop as soon as you know enough.

```bash
S=~/.agents/skills/website-dev/scripts/site_chat_runs.py
python3 $S prs --project <p> [--tenant <t>] --days 30     # 1. every chat-made PR: outcome, agent time, ask→decision
python3 $S session --project <p> --questions <session>    # 2. one conversation: asks, review turns, gaps
python3 $S steps --project <p> <run-id> [--all]           # 3. one run: failed calls, slow gaps, doc reads
```

> [!NOTE]
> **PR-first:** a chat change's branch is `<prefix>/<run_id>`, so GitHub lists every one; `rp run sessions`
> can miss a conversation. GitHub is also the only place the outcome lives: MERGED = published, CLOSED =
> declined, OPEN = nobody decided. An ask that never became a PR shows only in `rp run sessions` (step 2).
> Traces hold share tokens: the script keeps them in a 0700 cache and never prints a `?t=` link.

## What to look for

| Signal | Usually means | Fix lives in |
|---|---|---|
| OPEN PRs, or two PRs for one ask | a retry opened a new proposal instead of amending; orphans | host (close/amend the session's open change) |
| Ask names a branch preview URL (`<branch>-site-…`), or the diff misses a recent commit | mirror behind `main` (hourly refresh), or the user meant a branch | operator: `rp … dev mirror refresh --repo <r>`; host: refresh on push |
| Session with an ask but no review turn | preview not reachable for the review (password gate) | site: gate credentials in the repo; host: say "review skipped" |
| Review verdict `unsure` on a footer or low section | screenshot cut off (tall page) | host review pages / selector |
| `FAIL … Not a git repository` | the mirror copy lost its `.git` | host `skills/website/change.md` § Workflow |
| `FAIL … 403` on a preview fetch | plain `urllib`/`curl` instead of `check_page.py` | host `skills/website/review.md` |
| Many `+20s` gaps on `/skills` reads, or > 120 s wall | agent re-reading docs, or installing tools to run site tests | host skill text: shorter, firmer rules |
| User re-asks a colour/name the agent asked about | site facts missing (brand palette, team) | the site's `AGENTS.md` |
| CLOSED right after the card | wrong change: read that ask and answer | case by case |

Turn each finding into the smallest fix where it lives, then re-run step 1 after the next batch of edits to
see the median and the orphans move. Healthy: agent median ~60 s, ask→decision a few minutes, no OPEN older
than a day.

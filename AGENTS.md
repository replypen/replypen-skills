# Working here

Public MIT skill source for developers who work WITH ReplyPen from their own repos. Each
`skills/<name>/SKILL.md` has `name` + `description` frontmatter and links its `references/`.
Consumers vendor a copy with `pnpm dlx skills add replypen/replypen-skills -s <name> -y`; `website-dev`,
`findability-score` and `product-visuals` are global instead: pjmuller/skills vendors them into its signed releases (`setup-refresh`).
Bump `website-dev`'s **Version** line when sites must require the new text (their AGENTS.md names the minimum).

Rules:
- Generic only. Project names, tenants, list ids and routing belong in the consumer's `replypen`
  wrapper, never here.
- `rp <cmd> --help` is command truth. Verify every command you write against it; keep examples
  few and link `--help` instead of copying flag lists.
- Never put a real share token, run URL with `?t=`, customer data or secret in an example.
- `SKILL.md` ≤ 80 lines, README ≤ 40; terse, no marketing. Keep its line under the H1 naming this repo
  as the only place to edit it: consumers commit copies that every refresh overwrites.
- Link check before committing: every relative Markdown link resolves, external links open:
  `for f in $(git ls-files '*.md'); do grep -oE '\]\([^)#]+' "$f" | cut -c3- | grep -v '://' | while read -r l; do [ -e "$(dirname "$f")/$l" ] || echo "BROKEN $f -> $l"; done; done`
- Install check: `pnpm dlx skills add replypen/replypen-skills -s replypen-core -y` in a scratch
  dir yields `.agents/skills/replypen-core/` and a `skills-lock.json` entry.

- **Website twin.** ReplyPen's private host skill `skills/website` (sibling checkout `../replypen`) is what
  the chat agent does in a run (no build or push: diff hand-over, preview card); `website-dev` is what a
  coding agent with a site checkout does. Shared, so change both in one task: `check_page.py` stays
  byte-identical (host side first; its `skills/website/tests/test_twin.py` fails on drift) and §Rules
  state the same editorial rules. Site facts live in the site's `AGENTS.md`, read by both.

- `website-kickstart` holds no company data: hosting accounts and credit lines come from the operator's
  fleet file (`--fleet`). ReplyPen's file and the forwarders behind the old
  `replypen-brain-skills/skills/website-kickstart/scripts/*.py` commands live in replypen-brain-skills; keep a
  forwarded script's name and arguments stable (customers' self-service instructions run them).
- Tests: CI (`.github/workflows/tests.yml`) runs one pytest per test directory; run the same loop locally.

Commit logical changes to `main`.

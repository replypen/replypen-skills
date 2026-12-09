# ReplyPen skills

Agent skills for developers working with [ReplyPen](https://replypen.com) from their own product
repositories: investigating a run the ReplyPen agent handled, reading an auto-filed escalation
ticket, and handing a finding back. MIT licensed.

**Holding only a ticket and a run link?** No install needed: read
[run-investigation.md](skills/replypen-core/references/run-investigation.md).

## Install

Repo-local (tracked copy under `.agents/skills/replypen-core` plus `skills-lock.json`):

```sh
pnpm dlx skills add replypen/replypen-skills -s replypen-core -y
```

Then add a thin project wrapper skill `replypen` next to it that owns your local config: project
and tenant names, ticket list ids, who owns the brain, which writes are allowed. The core is
replaced on update, so nothing project-specific lives in it.

The `rp` CLI (`rc` is an alias): `brew install --cask replypen/tap/rp` (macOS) or see
[replypen-cli](https://github.com/replypen/replypen-cli#install).

| Skill | Use when |
| --- | --- |
| [replypen-core](skills/replypen-core/SKILL.md) | you got a run link / escalation ticket, need a narrow production read, or must route a finding |
| [website-dev](skills/website-dev/SKILL.md) | you change a ReplyPen-edited website repo: local build, look, link check, branch preview |
| [help-search-tuneup](skills/help-search-tuneup/SKILL.md) | weekly: improve a help center's browser search from the visitor searches ReplyPen logs |
| [product-visuals](skills/product-visuals/SKILL.md) | drawn product screens on a website: screenshots that enlarge, or a mini step-by-step tour, from one HTML source |
| [findability-score](skills/findability-score/SKILL.md) | before/after score of how well a site is found in Google and AI assistants, as a plain HTML report; monthly report |
| [website-kickstart](skills/website-kickstart/SKILL.md) | provision a tenant's chat-editable website in one command; the whole tenant-site playbook (teaser, edit loop, go-live, teardown) |

`website-dev`, `findability-score` and `product-visuals` are **global** skills, never a repo copy: on our team's machines
`setup-refresh` (pjmuller/skills, which vendors them at a recorded commit) installs and updates them; others run
`pnpm dlx skills add replypen/replypen-skills -s website-dev -g -y` (same for the others). A site's `AGENTS.md` names the minimum version.
A repo copy of `help-search-tuneup` goes in the site's root `.replypenignore` with `/skills-lock.json`: the ReplyPen
chat agent cannot build or push, so the loop would only confuse it.

Brain authoring (the agent's own knowledge repo) is documented in [replypen-brain-skills](https://github.com/replypen/replypen-brain-skills).

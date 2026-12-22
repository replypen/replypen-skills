---
name: findability-score
description: "Score how well a website is found in Google and AI assistants (ChatGPT, Perplexity, Google AI), old vs new site, as one plain HTML report (nl/en) for a non-technical owner; also a monthly report. Use for \"score <old url> vs <new url>\", \"hoe goed word ik gevonden\", an SEO/GEO before-after of a rebuilt site. Fixing findings: website-dev seo-geo.md."
---

# findability-score

Edit in [replypen/replypen-skills](https://github.com/replypen/replypen-skills) only: installed copies are overwritten on update.

One command, one self-contained HTML page: a headline score out of 100 for the current and the new site, Google and
AI-assistant sub-scores, load time on a phone, the plain parts, and always 4 next steps (also on a perfect score:
then content steps). Deterministic: ~25-30 fetch-and-parse checks (no LLM), so the same site gives the same score.
Sample: home, up to 10 menu pages, the rest per page type in proportion to its size (so offer pages get measured). Stdlib Python; `--lighthouse` adds mobile
speed through `pnpm dlx lighthouse` + local Chrome (median of `--runs 3`).

```bash
S=~/.agents/skills/findability-score/scripts/score_site.py   # this skill's scripts/ (global install)
python3 $S compare https://www.old.example https://preview.example --lang nl --name "Organisatie X" \
  --assume-indexable new --lighthouse --profile local|online --json scores.json --out report-nl.html \
  [--rankings rankings.json] [--ai-answers ai.json] [--ideas ideas.json]
python3 $S compare … --reuse --json scores.json --lang en --out report-en.html   # second language, no re-crawl
python3 $S monthly history.json --lang nl --out monthly.html                     # month-by-month report
```

- **Profile:** `local` (default) = one address; without a known town (`--city` or schema address) the town check
  drops. `online` = an organisation with offers in many places (camp organiser, webshop): no local-business checks
  (phone/address on every page, hours, town in the home title, FAQ markup); instead its offers: date, town, age and
  price readable as text on each offer page (weight 4), offers not past (3), a page per town or venue that lists
  its offers (3), the town in each offer's title (2), offer facts in JSON-LD (1), `sameAs` profiles (1). No offer in
  the code → the biggest group of non-menu pages stands in for the offer pages. findability-service does not pass
  a profile to the engine yet: its scores are unchanged.
- **Preview sites:** a preview with `noindex`/`Disallow: /` scores zero on access. `--assume-indexable new` counts
  that one switch as "on at go-live" and the report says so. Score the preview URL, not localhost: speed and
  AI-bot blocking only show on the real host.
- **Rankings and AI answers are inputs, not crawled:** this needs paid SERP/LLM data. Fetch them with whatever data
  tool the project has (one call per term), store the raw answers, pass the summaries:
  `rankings.json` = `{"rows":[{"term","where":"google|maps","position":3|null}]}`,
  `ai.json` = `[{"question","engine","mentioned":true}]`. Present them as "today", measured on the current site.
- **Report extras (compare, never in the score):** share of the new site's running text copied word for word from
  the old one (a neutral fact + tip from 40%); "your offers become your own text" when the old site loads them in a
  widget of another host (Google reads it only when rendering, AI crawlers see an empty space); dead links on the
  old site that the new site catches (old sampled pages' links, 150 max, 3 at a time: hosts block faster).
- **`ideas.json`** = `[{"title","why","lang"}]`: ideas specific to this organisation from what you saw (reviews, a page per
  offer, an English fact the AI got wrong). Shown first; the heaviest checks the new site still misses fill up.
- **Monthly history** = `{"name","sample":bool,"note","launch_after":0,"months":[{"label","google","ai",
  "rankings":{term:pos},"ai_mentions":[n,of],"done":[…],"next":[…]}]}`. `sample: true` shows a "fictional figures"
  callout with `note`; `launch_after` = index of the month after which the new site went live (chart marker).
- Tests (offline, stdlib): `python3 -m unittest discover -s ~/.agents/skills/findability-score/scripts`.

## What the parts mean (labels are in the report, both languages)

| Part | Checks | Channel |
|---|---|---|
| Every page says what it is about | title 15-65 chars + unique per language, description 50-170 + unique, one h1, `lang`, canonical, Open Graph, alt text | both |
| Google and AI can read everything | 200s, https, no noindex, robots.txt allows Google + GPTBot/ClaudeBot/PerplexityBot/OAI-SearchBot, those bots really get a 200 (CDN bot blocking), sitemap, text without JS | both |
| Your details are unambiguous | LocalBusiness-type JSON-LD, its fields (address, phone, hours, geo/map, image, sameAs), valid JSON, phone on every page, tel:/mailto: | both |
| Answers to what people ask | a visible FAQ, FAQPage markup, ≥200 words, subheadings, town in title/first lines; online: offer facts as text, a page per place | mostly AI |
| Found in English too | hreflang on every page (only when the site has 2+ languages) | both |
| Fast on a phone | Lighthouse mobile performance (fallback: page weight + server time) | Google |

## Rules

- What the council (Opus, Astra, Gemini, 2026-12) found does not move Google or AI citations stays out of the score:
  meta-description quality, FAQs per page, on-site testimonials, near-duplicate theme text across dates. Event and
  FAQ rich results are not shown in Belgium/Dutch or at all (FAQ since 7 May 2026): markup weighs little.
- Tips and labels stay sector-neutral (this tool scores dentists, camp organisers and more alike): no
  "practice", "patients" or a schema type of one sector in shared texts; sector words go in `ideas.json`.
- Never promise rankings or AI mentions: the report's method note says so; keep it.
- A score is evidence, not a goal: fix what helps visitors ([website-dev seo-geo.md](../website-dev/references/seo-geo.md)),
  never a check for its own sake (no `llms.txt`, no FAQ written for the score).
- Show the report in a browser before sending it (light, phone width too). Old site worse on a part? Say it plainly.

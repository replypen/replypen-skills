# Alt text: what each image says when it cannot be seen

A screen reader reads the alt aloud, search engines index it, and AI answer engines and help-center bots
(ReplyPen's KB bundle) quote it in place of the image. Write it for a person who cannot see the image and
needs what it adds to **this** page. Write it in the same pass as the page: whoever adds an image writes its alt.

> [!TIP]
> Test: read the paragraph aloud with the alt in place of the image. Nothing missing, nothing said twice? Good.

## Which alt (after the [W3C decision tree](https://www.w3.org/WAI/tutorials/images/decision-tree/))

| The image is… | Alt | Example |
|---|---|---|
| A photo that adds content | Who/what/where that matters here, 5-15 words | `Kinderen bouwen een vlot aan de Maas tijdens het tienerkamp` |
| A UI screenshot in a help article | The screen and the state the step leads to, naming the control it points at; not the step text again | `ClickUp settings, Integrations tab, with ProBackup listed as connected` |
| Text in an image (banner, quote card, price) | That text, word for word (better: put the text in the HTML) | `Inschrijven vanaf 1 maart` |
| A logo | `<Name> logo`; in a link: where the link goes | `ProBackup home` |
| The only content of a link or button | Where it goes or what it does, never what it looks like | `Open the restore guide` |
| A chart, map or diagram | Its conclusion in one sentence; the details in the page text next to it | `Parking map: park at the practice, not on the driveways` |
| Decoration: pattern, divider, an icon beside the same word, a card photo that only repeats the card title | Empty: `alt=""` (in Markdown use an HTML `<img alt="">` or the site's decorative component) | |

## Rules

- **The page's language**, plain words, ≤ 125 characters, no full stop needed.
- Only what is **visible and true**: never invent a name, place or claim. A person: name and role when the
  page names them (`Tandarts Lies Peeters`), else what they do (`Monitor helpt een kind met klimmen`).
- Never: `image of…`, `foto van…`, a file name, keywords, the caption or nearby sentence again, one alt on
  several different images.
- Help screenshots: the reader is mid-task; say what they should **see** so they can confirm they are in the
  right place. A step already says "click Save": the alt says where Save sits and what the screen shows.
- A site's `AGENTS.md` wins where it differs (e.g. a site that marks decorative images with a component).

## Lint: [`scripts/alt_lint.py`](../scripts/alt_lint.py)

Stdlib Python, runs on Markdown sources and built HTML. Errors fail the build; warnings fail with `--strict`.

```bash
python3 scripts/alt_lint.py _site                   # in build.sh, after the build (a vendored copy: CI has no ~/.agents)
python3 scripts/alt_lint.py src/content --strict    # Markdown sources, warnings fail too
python3 scripts/alt_lint.py _site --json            # every image + alt + findings (inventory, backfill input)
```

<details><summary>Codes</summary>

| Code | Level | Meaning |
|---|---|---|
| `alt-missing` | error | `<img>` without an `alt` attribute |
| `link-unnamed` | error | a link whose only content is an image with an empty alt |
| `alt-empty` | warning | a Markdown image with `![](…)`: Markdown images are content |
| `alt-short` | warning | under 2 words (logos exempt) |
| `alt-long` | warning | over 125 characters |
| `alt-filename` | warning | a file name or slug (`IMG_2041`, `team-foto-2024`) |
| `alt-prefix` | warning | starts with "image of", "foto van", … |
| `alt-copies-text` | warning | the alt (or what follows its `Label:`) is already text on the page |
| `alt-duplicate` | warning | one alt on 3+ different images in one page (2 = a light/dark pair; logos exempt) |

Skip one image: `data-alt-lint="off"` on the `<img>`, or `<!-- alt-lint: off -->` on the Markdown line.
An HTML `alt=""` counts as decorative and is only totalled.
</details>

Vendor it: copy the file into the site's `scripts/` (refresh from this skill, never edit the copy) and add the
line to `build.sh`. Start without `--strict` on a site with a backlog; switch it on once the backfill landed.

## Backfill (existing images)

New pages never need this: their alt is written with the page. For a backlog:

1. `alt_lint.py <built site> --json` → the images to fix (missing, empty in Markdown, flagged).
2. Per image, give the model the image itself, the page title, its language and the text around it, plus
   this file. The model also says when an image is decorative (→ `alt=""`).
3. Model: **Sol (high)** through the Codex CLI (`codex exec -m <sol> -i <images…>`, OpenAI credits), or Sonnet
   when no OpenAI seat is at hand; both are good enough. A reviewer of the other family reads 10% (at least 10)
   with the image open; a wrong fact or the wrong element described sends the batch back.
   Known misses to check: Sol calls customer logos on a map or wall decorative (they need the name);
   Sonnet now and then answers in the wrong language on a page in a third language.
   **Photos of people on a customer's site** (children at camps, patients, staff): sending them to another provider
   needs that site's OK, and Auto mode blocks it. Then the agent's own model writes them with every image open
   and rereads 10% itself; no other-family reviewer.
   A page a generator writes (a daily job, a CMS sync): fix the alts in the generator or its data, not in the output.
4. Write the alts into the sources (Markdown, YAML, templates), build, lint, and **merge on a green build**: an
   alt-text-only pull request needs no owner OK on the preview, also where the site asks one for every change and
   where a lightbox shows the alt as a caption (owner decision 2026-12; [SKILL.md](../SKILL.md) § maintenance).

<details><summary>Eval behind the model choice (2026-12, 29 images, 13 sites)</summary>

Same brief and this file; help screenshots, camp and practice photos, logos, decorative edges; NL, EN, PT.
Three blind judges, 1-5 against this file (current alts: 2.0-2.6):

| Judge | Sol high | Sonnet |
|---|---|---|
| Opus | 3.93 | 4.79 |
| Sol | 4.52 | 4.07 |
| Gemini (neutral) | 3.38 | 3.38 (best pick: Sol 16, Sonnet 13) |

Each family's judge prefers its own model; the neutral judge ties them. Tie → the model whose credits are
plentiful (Sol). Never let one family both write and judge.
</details>

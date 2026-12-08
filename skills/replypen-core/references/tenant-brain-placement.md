# Tenant brain placement: setting, project brain or tenant brain

**Intent.** Tenants teach their own brain (side panel notes, consolidation lessons). A lesson that
landed there can still be in the wrong place: a fact a **profile field** owns belongs in the setting,
so the projected paragraph in the shared brain renders it right; a lesson true for **every** tenant
belongs in the project brain. A periodic review moves those; a tenant-specific lesson stays.

## When

During the project's periodic review (the wrapper names it, e.g. a mail review), over tenant brain
commits since the last review. Each commit's trailers name the run(s) and thread it came from: open
those with `rp run debug <run-id>` before judging.

## Route each new tenant brain line

| The line is… | Move it to | How |
|---|---|---|
| A value a profile field declares (`rp project tenant profile schema`), or contradicts what the projection renders (`rp dev brain render`) | the **setting** | by the field's source of truth (below), then remove the brain line |
| True for every tenant (product or flow behaviour, no tenant fact) | the **project brain** | the project brain's normal publish path; remove the tenant line once live |
| This tenant's own quirk, contact or rule with no profile field | stays | nothing |

Never copy one tenant's fact into the project brain or another tenant. When unsure, leave it.

## Source of truth decides how a setting changes

- **ReplyPen holds the value** (no upstream sync for that key): `rp project tenant profile set <slug>
  key=value`, validated against the schema; the next run renders it.
- **The product syncs the value** (the product pushes its settings to ReplyPen): change it in the product,
  through the wrapper's sanctioned write path, then trigger that tenant's sync or wait for the nightly
  run. A ReplyPen-side edit of a synced key is overwritten on the next sync.

The wrapper lists which keys are synced and the product's write and sync commands. A setting is the
customer's own configuration: change it only where the wrapper allows, with the confirmation it requires.

## Removing the tenant brain line

Clone the tenant brain (`rp dev brain clone <project> --tenant <slug> --temp`, or its GitHub repo),
delete the line, commit with the moved-to target and the source run id in the message, publish
(`rp dev brain publish --help`). Only after the setting or project brain change is live.

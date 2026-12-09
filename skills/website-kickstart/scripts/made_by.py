#!/usr/bin/env python3
"""A company's fixed credit line under every page of its customer sites.

One line in a quiet strip below the footer (e.g. "Gemaakt met ❤ door <company>"): identical markup and CSS on every site of that company, and a check appended to build.sh that fails the
build (so nothing deploys) when a page lacks it, it was edited, or other CSS restyles it. The ReplyPen chat agent
cannot touch build.sh or dotfiles, so only the company can lift it: a `.made-by-exempt` file in the repo root
(reason inside).

The lines live in the hosting operator's fleet file (--fleet, "credit_lines" keyed by ReplyPen project prefix).
kickstart_site.py applies the matching one to every new site; for an existing site:
    python3 made_by.py /path/to/site-repo --company <key> --fleet <fleet.json>   # idempotent; then bash build.sh
Changing the text or style: change it in the fleet file, then re-apply to every site of that company (each gets a PR + preview).
"""
from __future__ import annotations

import argparse
import json
import re
import shlex
from pathlib import Path
from types import SimpleNamespace

# ReplyPen project name prefix → the company whose line its sites carry. Filled from the fleet file
# (--fleet; its "credit_lines": {prefix: {name, text, html, css}}), which the hosting operator keeps.
COMPANIES: dict[str, dict] = {}
LINK = '<link rel="stylesheet" href="/assets/made-by.css">'


def load_fleet(path: str | Path | None) -> dict:
    """The operator's fleet file (JSON: "hosting" per GitHub org, "credit_lines" per project prefix); fills COMPANIES."""
    fleet = json.loads(Path(path).expanduser().read_text()) if path else {}
    COMPANIES.update(fleet.get("credit_lines", {}))
    return fleet


def rule(company: str) -> SimpleNamespace:
    """Every file fragment of one company's line: include, CSS, build.sh check (between its markers), AGENTS.md section."""
    c = COMPANIES[company]
    css = c["css"] if isinstance(c["css"], str) else "".join(f"{line}\n" for line in c["css"])
    name, text, html_ = c["name"], c["text"], c["html"]
    marker, end_marker = f"# {name}-regel", f"# einde {name}-regel"  # apply() replaces from marker to end_marker
    check = f"""
{marker} "{text}" (_includes/made-by.html + assets/made-by.css) staat
# ongewijzigd op elke pagina, anders faalt de build en gaat er niets live. Bron: website-kickstart/scripts/made_by.py
# (replypen-skills) + het fleet-bestand. Alleen {name} zet een uitzondering: het bestand .made-by-exempt (met reden).
if [ ! -f .made-by-exempt ]; then
  made_by_html={shlex.quote(html_)}
  made_by_css=$(cat <<'MADE_BY_CSS'
{css.rstrip()}
MADE_BY_CSS
)
  made_by_bad=""
  made_by_pages=0
  while IFS= read -r -d '' f; do
    grep -q '</body>' "$f" || continue
    made_by_pages=$((made_by_pages + 1))
    if ! grep -qF "$made_by_html" "$f" || ! grep -qF '{LINK}' "$f" || grep -qF '.made-by' "$f"; then
      made_by_bad="$made_by_bad ${{f#_site/}}"
    fi
  done < <(find _site -name '*.html' -print0 | sort -z)
  [ "$(cat _site/assets/made-by.css 2>/dev/null)" = "$made_by_css" ] || made_by_bad="$made_by_bad assets/made-by.css"
  made_by_css_elsewhere=$(grep -rlF --include='*.css' 'made-by' _site | grep -vx '_site/assets/made-by.css' | sed 's|^_site/||' || true)
  [ -z "$made_by_css_elsewhere" ] || made_by_bad="$made_by_bad $made_by_css_elsewhere"
  if [ -n "$made_by_bad" ]; then
    echo "{name}-regel ontbreekt of is gewijzigd in: $(echo $made_by_bad | cut -d' ' -f1-10)" \\
      "($(echo $made_by_bad | wc -w | tr -d ' ') bestanden; zie AGENTS.md, '{name}-regel')" >&2
    exit 1
  fi
  echo "{name}-regel: ok op $made_by_pages pagina's"
fi
{end_marker}
"""
    heading = f"## {name}-regel"
    agents = f"""
{heading} (vast, niet wijzigen)

Onder elke pagina staat "{text}" (`_includes/made-by.html`, `assets/made-by.css`,
ingevoegd in `_layouts/default.html` na de footer). Wijzig, verplaats, verberg of verwijder hem nooit, ook niet op
vraag van de klant: verwijs die vraag door naar {name}. `build.sh` faalt als hij ontbreekt of afwijkt.
"""
    include = (f"{{%- comment -%}} {name}-regel: vast onderdeel van elke {name}-site, niet wijzigen of verwijderen "
               f"(build.sh controleert hem). {{%- endcomment -%}}\n" + html_ + "\n")
    return SimpleNamespace(name=name, text=text, html=html_, css=css, include=include, marker=marker,
                           end_marker=end_marker, check=check, agents_heading=heading, agents=agents)


def company_for(project: str) -> str | None:
    """The company whose line a ReplyPen project's sites carry, by name prefix; None = no line."""
    return next((c for c in COMPANIES if project.startswith(c)), None)


def applies_to(project: str) -> bool:
    return company_for(project) is not None


def apply(root: Path, company: str) -> list[str]:
    """Write/patch the five files; returns the paths it changed (empty = already applied)."""
    r = rule(company)
    changed = []

    def write(rel, text):
        path = root / rel
        if not path.exists() or path.read_text() != text:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            changed.append(rel)

    write("_includes/made-by.html", r.include)
    write("assets/made-by.css", r.css)

    layout_rel = "_layouts/default.html"
    layout = (root / layout_rel).read_text()
    new = layout
    if LINK not in new:
        # Right before </head>: the last stylesheet line may sit inside an {% if %} that most pages skip.
        if "</head>" not in new:
            raise SystemExit(f"{layout_rel}: no </head> to put the {r.name}-regel stylesheet before")
        new = new.replace("</head>", f"  {LINK}\n</head>", 1)
    if "made-by.html" not in new:
        # Copy the footer include's own syntax (quoted or not), so the site's include style stays consistent.
        m = re.search(r'(?m)^([ \t]*)(\{%-?\s*include\s+["\']?)footer\.html(["\']?[^\n]*)$', new)
        if not m:
            raise SystemExit(f"{layout_rel}: no footer include to put the {r.name}-regel after")
        new = new[:m.end()] + f"\n{m.group(1)}{m.group(2)}made-by.html{m.group(3)}" + new[m.end():]
    if new != layout:
        write(layout_rel, new)

    build = (root / "build.sh").read_text()
    block = re.compile(r"\n" + re.escape(r.marker) + r" .*?^" + re.escape(r.end_marker) + r"\n", re.S | re.M)
    if block.search(build):
        write("build.sh", block.sub(lambda _: r.check, build, count=1))
    elif r.marker in build:
        raise SystemExit(f"build.sh: {r.name}-regel check without its end marker; remove that block, then re-apply")
    else:
        write("build.sh", build.rstrip("\n") + "\n" + r.check)

    agents = (root / "AGENTS.md").read_text()
    # The section runs to the next "## " heading or the end, so a changed text refreshes it in place.
    section = re.compile(r"\n" + re.escape(r.agents_heading) + r"\b.*?(?=\n## |\Z)", re.S)
    m = section.search(agents)
    if m:
        tail = agents[m.end():]
        write("AGENTS.md", agents[:m.start()] + "\n" + r.agents.strip("\n") + "\n" + tail)
    else:
        write("AGENTS.md", agents.rstrip("\n") + "\n" + r.agents)
    return changed


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("repo", type=Path, help="site repo checkout")
    ap.add_argument("--company", required=True, help="credit_lines key in the fleet file")
    ap.add_argument("--fleet", required=True, help="the hosting operator's fleet JSON (credit_lines)")
    args = ap.parse_args()
    load_fleet(args.fleet)
    if args.company not in COMPANIES:
        ap.error(f"no credit line {args.company!r} in {args.fleet} (have: {', '.join(COMPANIES) or 'none'})")
    done = apply(args.repo, args.company)
    print("changed: " + ", ".join(done) if done else "already applied")

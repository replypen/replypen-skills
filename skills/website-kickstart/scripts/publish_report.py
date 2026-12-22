#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=10"]
# ///
"""Publish an old-vs-new report (ui-compare output) on an unlisted, noindex web address for a non-technical reader.

    uv run $KIT/scripts/publish_report.py <report dir> --fleet <fleet.json> --org <org> --slug <tenant>   # prints the URL
    … --dry-run      # only build <report dir>/web/ (look at it locally)
    … --teardown     # delete the Worker; the address stops working
    … --into ~/code/<org>/site-<t>/voorstellen/voor-na   # write it into a site repo instead (behind its gate), no Worker
    … --redirect https://site-<t>.<SUB>.workers.dev/voorstellen/voor-na/   # the published address now forwards there
    uv run $KIT/scripts/publish_report.py <page.html> --fleet … --org <org> --slug <tenant>-vindbaarheid   # one self-contained page

One Cloudflare Worker per report on the company's sites account (fleet file "hosting", same deploy token as the sites):
`report-<slug>-<random>.<SUB>.workers.dev`. The random part is the only secret: nothing links to it, workers.dev
has a wildcard certificate (no name in certificate logs), and every page says noindex. A republish reuses the name
in `<report dir>/published.json`, so a link already sent keeps working. Images are separate WebP files, lazy-loaded:
a phone shows the first rows at once instead of downloading one 5 MB page.

--into DIR puts the same build inside a site checkout (one host, one password with the proposal page): the folder is
served as-is, and when the site carries a company credit line (`_includes/made-by.html`, made_by.py) the page gets it
too, so the site's build check passes. --redirect URL then turns the old unlisted address into a 301 to it, so links
already sent keep working (the reader now passes the site's password gate).
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import secrets
import shutil
import string
import subprocess
import sys
from pathlib import Path

WIDTH = 1600  # wide enough to read when zoomed
QUALITY = 80
NOINDEX = '<meta name="robots" content="noindex, nofollow">'
HEADERS = "/*\n  X-Robots-Tag: noindex, nofollow\n  Referrer-Policy: no-referrer\n  Cache-Control: no-cache\n"


def webp(src: Path, dst: Path) -> None:
    from PIL import Image
    with Image.open(src) as im:
        im = im.convert("RGB")
        if im.width > WIDTH:
            im = im.resize((WIDTH, round(im.height * WIDTH / im.width)), Image.LANCZOS)
        im.save(dst, "WEBP", quality=QUALITY, method=6)


def build(report: Path, web: Path, page_file: Path | None = None) -> int:
    """<report>/index.html (relative image links) → web/index.html + web/img/*.webp; returns the image count.
    page_file: one self-contained page (a findability report) instead of a ui-compare folder."""
    page = (page_file or report / "index.html").read_text()
    shutil.rmtree(web, ignore_errors=True)
    (web / "img").mkdir(parents=True)
    done: dict[str, str] = {}

    def swap(m: re.Match) -> str:
        attr, rel = m.group(1), html.unescape(m.group(2))
        if rel.startswith(("data:", "http:", "https:", "/", "#")):
            return m.group(0)
        if rel not in done:
            src = report / rel
            if not src.is_file():
                sys.exit(f"missing image {src}")
            name = re.sub(r"[^a-z0-9-]+", "-", Path(rel).with_suffix("").as_posix().lower()).strip("-") + ".webp"
            webp(src, web / "img" / name)
            done[rel] = f"img/{name}"
        return f'{attr}="{done[rel]}"'

    # image sources, and links to a full image (the report's zoom links, its no-JavaScript fallback)
    page = re.sub(r'\b(src|href)="([^"]+?\.(?:png|jpe?g|webp|gif))"', swap, page, flags=re.I)
    for rel in re.findall(r'<script src="([^":]+\.js)"', page):  # the page's own script files (ui-compare: report.js)
        shutil.copyfile(report / rel, web / rel)
    page = page.replace('<meta charset="utf-8">', '<meta charset="utf-8">' + NOINDEX, 1)
    (web / "index.html").write_text(page)
    (web / "_headers").write_text(HEADERS)
    (web / "robots.txt").write_text("User-agent: *\n")  # no Disallow: a blocked crawler never sees the noindex
    return len(done)


def site_root(folder: Path) -> Path | None:
    """The site checkout holding folder (it has a _layouts or _includes dir), or None."""
    for p in [folder, *folder.parents]:
        if (p / "_includes").is_dir() or (p / "_layouts").is_dir():
            return p
    return None


def add_credit(page_file: Path, root: Path) -> bool:
    """The site's company credit line (made_by.py's include, template comments dropped) on a static page."""
    include = root / "_includes" / "made-by.html"
    if not include.is_file():
        return False
    html_ = re.sub(r"\{%-?\s*comment\s*-?%\}.*?\{%-?\s*endcomment\s*-?%\}\s*", "", include.read_text(), flags=re.S).strip()
    page = page_file.read_text()
    link = '<link rel="stylesheet" href="/assets/made-by.css">'
    if link not in page:
        page = page.replace("</head>", f"{link}</head>", 1)
    if html_ not in page:
        page = page.replace("</body>", f"{html_}\n</body>", 1)
    page_file.write_text(page)
    return True


def into(report: Path, dst: Path, page_file: Path | None) -> int:
    """Build into a site folder: the page, its images and scripts (no _headers or robots.txt: the site has its own)."""
    tmp = dst.parent / f".{dst.name}.building"
    count = build(report, tmp, page_file)
    (tmp / "_headers").unlink()
    (tmp / "robots.txt").unlink()
    root = site_root(dst.parent)
    if root:
        add_credit(tmp / "index.html", root)
        # its own files by absolute path: a site that drops trailing slashes serves /a/b/ as /a/b, where "img/x"
        # would resolve to /a/img/x
        prefix = "/" + dst.relative_to(root).as_posix().strip("/") + "/"
        page = (tmp / "index.html").read_text()
        page = re.sub(r'\b(src|href)="(?![a-z]+:|/|#)([^"]+)"',
                      lambda m: f'{m.group(1)}="{prefix}{m.group(2)}"' if (tmp / m.group(2)).exists() else m.group(0), page)
        (tmp / "index.html").write_text(page)
    shutil.rmtree(dst, ignore_errors=True)
    tmp.rename(dst)
    return count


def token_from_file(path: str, name: str) -> str:
    p = Path(path).expanduser() if path else None
    if not p or not p.is_file():
        return ""
    for line in p.read_text().splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key.removeprefix("export ").strip() == name:
            return value.strip().strip('"').strip("'")
    return ""


def worker_name(report: Path, slug: str) -> str:
    rec = report / "published.json"
    if rec.is_file():
        return json.loads(rec.read_text())["worker"]
    clean = re.sub(r"[^a-z0-9-]+", "-", slug.lower()).strip("-")[:30]
    alphabet = string.ascii_lowercase + string.digits
    return f"report-{clean}-{''.join(secrets.choice(alphabet) for _ in range(12))}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("report", type=Path, help="ui-compare --out directory (holds index.html), or one self-contained .html page")
    ap.add_argument("--fleet", type=Path, help="the hosting operator's fleet JSON (its \"hosting\" per org)")
    ap.add_argument("--org", help="GitHub org: a key of the fleet file's \"hosting\"")
    ap.add_argument("--slug", help="tenant slug, part of the address")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--teardown", action="store_true")
    ap.add_argument("--into", type=Path, help="write the page into this folder of a site checkout instead of a Worker")
    ap.add_argument("--redirect", help="republish the existing address as a 301 to this URL (after --into)")
    args = ap.parse_args()

    report = args.report.resolve()
    page_file = report if report.is_file() else None
    if args.into:  # a folder in a site checkout: no Worker, so no hosting account needed
        count = into(page_file.parent if page_file else report, args.into.resolve(), page_file)
        print(f"wrote {args.into} ({count} images)")
        return 0
    if not (args.fleet and args.org and args.slug):
        ap.error("--fleet, --org and --slug are needed to publish a Worker (not with --into)")
    hosting = json.loads(args.fleet.expanduser().read_text()).get("hosting", {})
    if args.org not in hosting:
        ap.error(f"no hosting account for {args.org!r} in {args.fleet}")
    org = hosting[args.org]
    if page_file:  # state and the built folder sit next to the page, named after it
        report = report.parent / f"{report.stem}.published"
        report.mkdir(exist_ok=True)
    name = worker_name(report, args.slug)
    url = f"https://{name}.{org['workers_subdomain']}.workers.dev/"
    env_name = org["deploy_token_env"]
    token = os.environ.get(env_name) or token_from_file(org.get("deploy_token_file", ""), env_name)
    env = {**os.environ, "CLOUDFLARE_API_TOKEN": token, "CLOUDFLARE_ACCOUNT_ID": org["account_id"]}
    wrangler = ["pnpm", "dlx", "wrangler@4"]

    if args.teardown:
        if not token:
            sys.exit(f"{env_name} is not set on this machine")
        subprocess.run([*wrangler, "delete", "--name", name, "--force"], env=env, check=True)
        (report / "published.json").unlink(missing_ok=True)
        print(f"deleted {url}")
        return 0

    web = report / "web"
    if args.redirect:
        if not args.redirect.startswith("https://") or not (report / "published.json").is_file():
            sys.exit("--redirect needs an https:// URL and an address published before (published.json)")
        shutil.rmtree(web, ignore_errors=True)
        web.mkdir(parents=True)
        (web / "_redirects").write_text(f"/ {args.redirect} 301\n/* {args.redirect} 301\n")
        (web / "index.html").write_text(f'<!doctype html><meta charset="utf-8">{NOINDEX}'
                                        f'<meta http-equiv="refresh" content="0; url={html.escape(args.redirect)}">')
        count = 0
    else:
        count = build(report, web, page_file)
    print(f"built {web} ({count} images)")
    if args.dry_run:
        return 0
    if not token:
        sys.exit(f"{env_name} is not set on this machine")
    subprocess.run([*wrangler, "deploy", "--name", name, "--assets", str(web), "--compatibility-date", "2026-11-01"],
                   env=env, check=True)
    record = {"worker": name, "url": url, "org": args.org, **({"redirects_to": args.redirect} if args.redirect else {})}
    (report / "published.json").write_text(json.dumps(record, indent=1) + "\n")
    print(url)
    return 0


if __name__ == "__main__":
    sys.exit(main())

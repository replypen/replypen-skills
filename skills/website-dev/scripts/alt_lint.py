#!/usr/bin/env python3
"""Lint image alt text in Markdown sources and HTML (built pages or templates).

Standard: ../references/alt-text.md. Stdlib only, so a site can vendor this file into its own `scripts/`
and run it in `build.sh` (refresh the copy from replypen/replypen-skills; never edit the copy).

    python3 alt_lint.py _site                     # built HTML: what visitors and crawlers get
    python3 alt_lint.py src/content/help --strict  # Markdown sources; --strict fails on warnings too
    python3 alt_lint.py _site --json > alts.json   # every image with its alt and findings (inventory, backfill)

Errors (exit 1): an <img> without an alt attribute; a link whose only content is an image without alt.
Warnings (exit 1 only with --strict): empty alt on a Markdown (content) image, too short, too long,
a file name, "image of…", text copied from the page, one alt on 3+ different images.
An empty alt in HTML counts as decorative (allowed, reported in the totals).
Skip one image: put `data-alt-lint="off"` on the <img>, or `<!-- alt-lint: off -->` on the Markdown line.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

MIN_WORDS = 2          # below this a content image says too little ("Dashboard"); logos are exempt
MAX_CHARS = 125        # screen readers read it in one go; longer belongs in the page text or a caption
COPY_MIN_CHARS = 20    # an alt this long that also appears verbatim in the page text is copied filler

MD_EXT = {".md", ".mdx", ".markdown"}
HTML_EXT = {".html", ".htm", ".njk", ".liquid", ".astro", ".hbs"}
SKIP_DIRS = {"node_modules", ".git", ".astro", ".cache", "vendor"}

MD_IMG = re.compile(r'!\[((?:[^\]\\]|\\.)*)\]\(\s*<?([^)\s>]+)>?(?:\s+["\'][^)]*["\'])?\s*\)')
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
CODE_SPAN = re.compile(r"(`+)[^`].*?\1")
TEMPLATED = re.compile(r"\{\{|\{%|^\s*\{|\$\{")
FILE_LIKE = re.compile(r"\.(png|jpe?g|gif|webp|avif|svg|heic)\b|^(img|dsc|dscn|pxl|image|screenshot|screen shot)[\s_-]*\d", re.I)
PREFIX = re.compile(
    r"^(an? )?(image|picture|photo|photograph|graphic|afbeelding|foto|beeld|plaatje|image|photo|bild)"
    r"\s+(of|van|de|du|des|von|vom)\b", re.I)
LOGO = re.compile(r"\blogo", re.I)


def words(s: str) -> list[str]:
    return re.findall(r"\w+", s, re.UNICODE)


def norm(s: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", s.lower()).split())


def check_alt(alt: str, page_text: str) -> list[tuple[str, str]]:
    """Warnings for a non-empty alt: [(code, message)]."""
    out = []
    a = alt.strip()
    slug = " " not in a and ("_" in a or a.count("-") >= 2) and not LOGO.search(a)
    if FILE_LIKE.search(a) or slug:
        out.append(("alt-filename", "looks like a file name; say what the image shows"))
    elif len(words(a)) < MIN_WORDS and not LOGO.search(a):
        out.append(("alt-short", f"{len(words(a))} word(s); say what it shows (≥{MIN_WORDS} words, logos exempt)"))
    if len(a) > MAX_CHARS:
        out.append(("alt-long", f"{len(a)} chars > {MAX_CHARS}; keep the point, move the rest to the page text"))
    if PREFIX.search(a):
        out.append(("alt-prefix", 'starts with "image of…"; a screen reader already says it is an image'))
    # "Brand screenshot: <a sentence from the page>" is still copied text: test with and without a leading label
    tails = {norm(a.rstrip("…. ")), norm(a.split(":", 1)[1].rstrip("…. ")) if ":" in a else ""}
    if any(len(t) >= COPY_MIN_CHARS and t in page_text for t in tails):
        out.append(("alt-copies-text", "repeats text already on the page; describe the image instead"))
    return out


class _Html(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.imgs: list[dict] = []
        self.text: list[str] = []
        self.links: list[dict] = []  # open <a> stack
        self.unnamed_links: list[tuple[int, dict]] = []
        self._skip = 0  # inside script/style/template: inert, not rendered

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag in ("script", "style", "template"):
            self._skip += 1
        elif self._skip:
            return
        elif tag == "a" and "href" in a:
            named = a.get("aria-label", "") + a.get("title", "") + ("labelledby" if a.get("aria-labelledby") else "")
            self.links.append({"line": self.getpos()[0], "text": named, "imgs": []})
        elif tag == "img":
            img = {"line": self.getpos()[0], "src": a.get("src", "") or a.get("data-src", ""),
                   "alt": a.get("alt"), "off": a.get("data-alt-lint") == "off",
                   "hidden": a.get("aria-hidden") == "true" or a.get("role") in ("presentation", "none"),
                   "named": bool(a.get("aria-label") or a.get("aria-labelledby"))}
            self.imgs.append(img)
            if self.links and not img["off"]:
                self.links[-1]["imgs"].append(img)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag == "a" and self.links:
            self.handle_endtag("a")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "template") and self._skip:
            self._skip -= 1
        elif tag == "a" and self.links:
            link = self.links.pop()
            if link["imgs"] and not link["text"].strip() and not any(
                    (i["alt"] or "").strip() or i["named"] for i in link["imgs"]):
                self.unnamed_links.append((link["line"], link["imgs"][0]))
            if self.links:  # nested anchors are invalid HTML; keep the text with the outer one
                self.links[-1]["text"] += link["text"]

    def handle_data(self, data):
        if self._skip:
            return
        self.text.append(data)
        if self.links:
            self.links[-1]["text"] += data


def lint_html(path: Path, src: str) -> tuple[list[dict], list[dict]]:
    p = _Html()
    p.feed(src)
    p.close()
    page_text = norm(" ".join(p.text))
    images, findings = [], []
    for img in p.imgs:
        if img["off"]:
            continue
        alt = img["alt"]
        rec = img["rec"] = {"file": str(path), "line": img["line"], "src": img["src"], "alt": alt, "kind": "html"}
        images.append(rec)
        if alt is None:
            if not img["hidden"] and not img["named"]:
                findings.append(_f(rec, "error", "alt-missing", "<img> has no alt attribute (content: describe it; decorative: alt=\"\")"))
        elif alt.strip() and not TEMPLATED.search(alt):
            findings += [_f(rec, "warning", c, m) for c, m in check_alt(alt, page_text)]
    for line, img in p.unnamed_links:
        f = _f(img["rec"], "error", "link-unnamed", "link whose only content is an image without alt: the alt must say where it goes")
        findings.append({**f, "line": line})
    return images, findings


def lint_md(path: Path, src: str) -> tuple[list[dict], list[dict]]:
    images, findings, fence = [], [], ""
    kept = []
    for line in src.splitlines():
        m = FENCE.match(line)
        if m and not fence:
            fence = m.group(1)
        elif m and fence and line.strip().startswith(fence) and not line.strip().strip(fence[0]):
            fence = ""
            line = ""
        kept.append("" if fence else CODE_SPAN.sub(lambda c: " " * len(c.group(0)), line))
    page_text = norm(MD_IMG.sub(" ", re.sub(r"<img\b[^>]*>", " ", "\n".join(kept))))
    for no, line in enumerate(kept, 1):
        if not line or "alt-lint: off" in line:
            continue
        for m in MD_IMG.finditer(line):
            alt = m.group(1).replace("\\", "")
            rec = {"file": str(path), "line": no, "src": m.group(2), "alt": alt, "kind": "md"}
            images.append(rec)
            if not alt.strip():
                findings.append(_f(rec, "warning", "alt-empty", "Markdown image without alt: say what it shows"))
            elif not TEMPLATED.search(alt):
                findings += [_f(rec, "warning", c, m_) for c, m_ in check_alt(alt, page_text)]
        if "<img" in line.lower():
            imgs, fs = lint_html(path, line)
            for r in imgs:
                r["line"] = no
            for f in fs:
                f["line"] = no  # findings keep their image (`_img`); only the line moves
            images += imgs
            findings += fs
    return images, findings


def _f(rec: dict, level: str, code: str, msg: str) -> dict:
    return {"file": rec["file"], "line": rec["line"], "src": rec["src"], "alt": rec["alt"],
            "level": level, "code": code, "message": msg, "_img": rec}


def duplicates(images: list[dict]) -> list[dict]:
    """One alt on three or more different images in one file: at least one of them is wrong."""
    seen: dict[str, set] = {}
    for r in images:
        a = (r["alt"] or "").strip()
        if a and not TEMPLATED.search(a):
            seen.setdefault(norm(a), set()).add(r["src"].split("?")[0])
    out, flagged = [], set()
    for r in images:
        a = norm(r["alt"] or "")
        # two files under one alt is the light/dark or header/footer variant of one picture; a logo may have more
        if a and len(seen.get(a, ())) > 2 and not LOGO.search(a) and a not in flagged:
            flagged.add(a)
            out.append(_f(r, "warning", "alt-duplicate", f"same alt on {len(seen[a])} different images in this file"))
    return out


def iter_files(paths: list[str]):
    for p in map(Path, paths):
        if p.is_file():
            yield p
        elif p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and f.suffix.lower() in MD_EXT | HTML_EXT and not SKIP_DIRS & set(f.parts):
                    yield f
        else:
            sys.exit(f"alt_lint: no such file or directory: {p}")


def lint_paths(paths: list[str]) -> tuple[list[dict], list[dict]]:
    images, findings = [], []
    for f in iter_files(paths):
        try:
            src = f.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        imgs, fs = (lint_md if f.suffix.lower() in MD_EXT else lint_html)(f, src)
        images += imgs
        findings += fs + duplicates(imgs)
    return images, findings


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("paths", nargs="+", help="files or directories (Markdown, HTML, templates)")
    ap.add_argument("--strict", action="store_true", help="warnings fail too (exit 1)")
    ap.add_argument("--json", action="store_true", help="print every image with its findings as JSON")
    ap.add_argument("--quiet", action="store_true", help="totals and errors only")
    a = ap.parse_args(argv)
    images, findings = lint_paths(a.paths)
    errors = [f for f in findings if f["level"] == "error"]
    warnings = [f for f in findings if f["level"] == "warning"]
    if a.json:
        by_img: dict = {}
        for f in findings:
            by_img.setdefault(id(f.pop("_img")), []).append(f["code"])
        for r in images:
            r["findings"] = by_img.get(id(r), [])
        json.dump({"images": images, "findings": findings}, sys.stdout, ensure_ascii=False, indent=1)
        print()
    else:
        for f in findings:
            if a.quiet and f["level"] != "error":
                continue
            alt = "(none)" if f["alt"] is None else repr(f["alt"][:60] + ("…" if len(f["alt"]) > 60 else ""))
            print(f'{f["file"]}:{f["line"]}: {f["level"]} {f["code"]}: {f["message"]} [{f["src"][:70]} alt={alt}]')
        decorative = sum(1 for r in images if r["kind"] == "html" and r["alt"] is not None and not r["alt"].strip())
        print(f"alt_lint: {len(images)} images, {len(errors)} errors, {len(warnings)} warnings, "
              f"{decorative} decorative (alt=\"\") · standard: website-dev references/alt-text.md", file=sys.stderr)
    return 1 if errors or (a.strict and warnings) else 0


if __name__ == "__main__":
    sys.exit(main())

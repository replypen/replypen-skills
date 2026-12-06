#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright==1.65.2", "pillow==12.1.0"]
# ///
"""Render a product-visual HTML source to PNG/WebP, preview it, or lint it.

  render.py SRC.html -o OUT.webp              screenshot (crop: [data-pv-shot], else .pv-stage, else the root)
  render.py SRC.html -o OUT-{step}.webp --all-steps   one image per tour step
  render.py SRC.html -o OUT.png --step 2      one tour step
  render.py serve SRC.html                    live harness URL to look at and click through (Ctrl-C stops)
  render.py check SRC.html ...                CSP/a11y lint (no browser needed; exit 1 on a problem)

SRC is a fragment (no <html>): it is wrapped in a white harness page that loads pv.css + pv.js from this skill
and the stylesheets named in the root element's data-pv-css="/assets/a.css /assets/b.css". Absolute URLs resolve
against --static DIR (repeatable; default: the current directory), so a site's own CSS, fonts and images load
like on the site. A full document (<html>) is served as-is. Viewport width: --width, else the root's
data-pv-width plus the harness margins (the stage is then exactly the mock's design width), else 1200. Scale 2 by default (crisp text); --max-width caps the output pixels.
"""
from __future__ import annotations

import argparse
import mimetypes
import http.server
import io
import urllib.parse
import re
import subprocess
import sys
import threading
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"
HARNESS_MARGIN = 2 * 24 + 2  # harness body padding + stage border, so a data-pv-width mock renders at zoom 1


def load(src: Path) -> tuple[str, bool]:
    text = src.read_text(encoding="utf-8")
    return text, bool(re.match(r"\s*(<!--.*?-->\s*)*<(!doctype|html)[\s>]", text, re.I | re.S))


def root_attr(text: str, name: str) -> str | None:
    m = re.search(r"<[a-z][^>]*\s" + re.escape(name) + r'="([^"]*)"', text, re.I)
    return m.group(1) if m else None


def harness(text: str, extra_css: list[str]) -> str:
    css = (root_attr(text, "data-pv-css") or "").split() + extra_css
    links = "".join(f'<link rel="stylesheet" href="{h}">' for h in ["/__pv/pv.css", *css])
    return ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"{links}<style>html,body{{margin:0;background:#fff}}body{{padding:24px}}</style></head>"
            f"<body>{text}<script src=\"/__pv/pv.js\"></script></body></html>")


def serve(src: Path, statics: list[Path], extra_css: list[str]) -> tuple[http.server.ThreadingHTTPServer, str]:
    text, full = load(src)
    page = (text if full else harness(text, extra_css)).encode()
    roots = [*statics, src.parent]

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):  # quiet
            pass

        def do_GET(self):
            path = urllib.parse.unquote(self.path.split("?", 1)[0].split("#", 1)[0])
            if path in ("/", "/__src"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(page)
                return
            if path.startswith("/__pv/"):
                file = ASSETS / path.removeprefix("/__pv/")
            else:
                file = next((r / path.lstrip("/") for r in roots if (r / path.lstrip("/")).is_file()), None)
            if not file or not file.is_file():
                self.send_error(404, f"not found in {', '.join(map(str, roots))}")
                return
            body = file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(file.name)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"


def step_count(text: str) -> int:
    m = re.search(r'class="pv-steps"[^>]*>(.*?)</ol>', text, re.S)
    return len(re.findall(r"<li[\s>]", m.group(1))) if m else 0


def render(args) -> int:
    from playwright.sync_api import sync_playwright

    src = Path(args.src).resolve()
    text, full = load(src)
    design = root_attr(text, "data-pv-width")
    width = args.width or (int(design) + (0 if full else HARNESS_MARGIN) if design else 1200)
    steps = list(range(1, step_count(text) + 1)) if args.all_steps else [args.step]
    if args.all_steps and not steps:
        sys.exit("--all-steps: no <ol class=\"pv-steps\"> items in the source")
    srv, url = serve(src, [Path(s).resolve() for s in args.static or ["."]], args.css or [])
    missing: list[str] = []
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception:  # first run after a Playwright update: fetch its matching headless browser once
                subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=True)
                browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": width, "height": 800}, device_scale_factor=args.scale)
            page.on("response", lambda r: r.status >= 400 and missing.append(f"{r.status} {r.url}"))
            page.goto(url, wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            for step in steps:
                if step:
                    page.evaluate("n => document.querySelectorAll('[data-pv-tour]').forEach(t => t.setAttribute('data-cur', n))", str(step))
                sel = args.selector or page.evaluate(
                    "() => ['[data-pv-shot]', '.pv-stage'].find(s => document.querySelector(s)) || 'body > :first-child'")
                out = Path(args.out.replace("{step}", str(step)) if "{step}" in args.out
                           else (re.sub(r"(\.\w+)$", rf"-{step}\1", args.out) if len(steps) > 1 else args.out))
                out.parent.mkdir(parents=True, exist_ok=True)
                save(page.locator(sel).first.screenshot(animations="disabled"), out, args.max_width)
            browser.close()
    finally:
        srv.shutdown()
    for m in sorted(set(missing)):
        print(f"error: {m} (the image may be missing styles or pictures)", file=sys.stderr)
    return 1 if missing else 0


def save(png: bytes, out: Path, max_width: int | None) -> None:
    from PIL import Image

    img = Image.open(io.BytesIO(png)).convert("RGB")
    if max_width and img.width > max_width:
        img = img.resize((max_width, round(img.height * max_width / img.width)), Image.LANCZOS)
    if out.suffix.lower() == ".webp":
        img.save(out, "WEBP", quality=90, method=6)
    elif out.suffix.lower() in (".jpg", ".jpeg"):
        img.save(out, "JPEG", quality=90)
    else:
        img.save(out, "PNG", optimize=True)
    print(f"{out}  {img.width}x{img.height}")


def check(paths: list[str]) -> int:
    bad = 0
    rules = [
        (r'\sstyle="', "inline style= (a strict CSP blocks it; use a class)"),
        (r"<script(?![^>]*\ssrc=)", "inline <script> (load pv.js as a file)"),
        (r"\son[a-z]+=", "inline event handler"),
        (r"<img(?![^>]*\salt=)", "<img> without alt"),
    ]
    for p in paths:
        text, _ = load(Path(p))
        for pat, msg in rules:
            for m in re.finditer(pat, text, re.I):
                print(f"{p}:{text.count(chr(10), 0, m.start()) + 1}: {msg}")
                bad += 1
        if "data-pv-tour" in text and 'class="pv-stage"' not in text:
            print(f"{p}: a tour needs a .pv-stage (it is made inert so the drawn buttons are not focusable)")
            bad += 1
    return 1 if bad else 0


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "check":
        return check(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == "serve":
        ap = argparse.ArgumentParser(prog="render.py serve")
        ap.add_argument("src")
        ap.add_argument("--static", action="append")
        ap.add_argument("--css", action="append")
        a = ap.parse_args(sys.argv[2:])
        srv, url = serve(Path(a.src).resolve(), [Path(s).resolve() for s in a.static or ["."]], a.css or [])
        print(url, flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            srv.shutdown()
        return 0
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("-o", "--out", required=True, help=".png, .webp or .jpg; {step} is replaced with --all-steps")
    ap.add_argument("--step", type=int, default=0, help="tour step to show (default: as authored)")
    ap.add_argument("--all-steps", action="store_true")
    ap.add_argument("--selector", help="element to crop (default: [data-pv-shot], else .pv-stage, else the root)")
    ap.add_argument("--width", type=int, help="viewport width in CSS px")
    ap.add_argument("--scale", type=float, default=2)
    ap.add_argument("--max-width", type=int, help="downscale output to at most this many pixels wide")
    ap.add_argument("--static", action="append", help="directory absolute URLs resolve against (repeatable)")
    ap.add_argument("--css", action="append", help="extra stylesheet URL for the harness (repeatable)")
    return render(ap.parse_args())


if __name__ == "__main__":
    sys.exit(main())

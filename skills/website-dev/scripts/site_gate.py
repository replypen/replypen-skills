"""Password gate for a site that is not public yet. Edit in replypen/replypen-skills only.

  python3 -I site_gate.py on  <site-dir> [--password P] [--paths /a /b]
                                                          gate on (keeps the stored password and paths; new password if
                                                          none). --paths: gate only these pages (a live site with a few
                                                          private ones); --paths with no value: the whole site again
  python3 -I site_gate.py off <site-dir>                  gate off at go-live (plain static assets again)
  python3 -I site_gate.py link <site-dir> <url>           print <url>/?toegang=<password>

One source of truth: .github/workflows/site-access.json in the site repo, bundled into every deploy and preview.
Idempotent; also upgrades a site gated the old way (Cloudflare secret SITE_PASSWORD). Commit, then push the
branch over SSH (a gh token without `workflow` scope cannot push .github/workflows/).
"""
import argparse
import json
import pathlib
import re
import secrets
import shutil
import urllib.parse

GATE = ".github/workflows/site-gate.js"
ACCESS = ".github/workflows/site-access.json"
DOC = "https://github.com/replypen/replypen-skills/blob/main/skills/website-dev/references/password-gate.md"
WHY = f"Deliberately in git: a low-stakes preview password, not access control. Why and how: {DOC}"
NOTE_START = "- **Password gate** (site not public yet)"
NOTE = (
    f"{NOTE_START}: `{GATE}` runs before the assets (`main` in `wrangler.jsonc`).\n"
    "  Way in: the browser prompt (any username) or a link with `?toegang=<password>` (cookie, 30 days). Password:\n"
    f"  `{ACCESS}`, the only place it lives (low stakes: keeps bots out, never reused elsewhere); you may give it\n"
    "  to the site owner. Gate on/off and new password: skill website-dev `scripts/site_gate.py`, never by hand.\n"
)
WRANGLER_KEYS = (
    "  // Password gate while the site is not public (.github/workflows/site-gate.js + site-access.json).\n"
    "  // Going public: `site_gate.py off` (skill website-dev).\n"
    f'  "main": "{GATE}",\n'
)
ASSETS_OPEN = '  "assets": {\n    "directory": "./_site",\n'
ASSETS_GATED = ASSETS_OPEN + '    "binding": "ASSETS",\n    "run_worker_first": true,\n'
SPARSE_PLAIN = "          sparse-checkout: ${{ env.WRANGLER_CONFIG }}\n"
SPARSE_GATED = (
    "          # Password gate (site_gate.py): used only when wrangler.jsonc names site-gate.js as `main`.\n"
    "          sparse-checkout: |\n"
    "            ${{ env.WRANGLER_CONFIG }}\n"
    f"            {GATE}\n"
    f"            {ACCESS}\n"
)


LEAKS = ".gitleaks.toml"
LEAKS_RULE = (
    "# site_gate.py: the preview password in .github/workflows/site-access.json is deliberately in git (low stakes,\n"
    f"# not access control): {DOC}\n"
    "[extend]\nuseDefault = true\n\n[allowlist]\n"
    "paths = ['''\\.github/workflows/site-access\\.json''']\n"
)


def allow_password_in_git(root: pathlib.Path) -> None:
    """Secret scans (gitleaks pre-push) would block the deliberate password file: allowlist that one path."""
    p = root / LEAKS
    if not p.exists():
        p.write_text(LEAKS_RULE)
    elif "site-access" not in p.read_text():
        print(f"note: {LEAKS} exists; add an allowlist path for {ACCESS} so secret scans accept it")


def new_password(root: pathlib.Path) -> str:
    name = re.sub(r"-wt-.*$", "", root.resolve().name.removeprefix("site-").lower())  # a worktree's suffix
    slug = re.sub(r"[^a-z0-9]", "", name)[:12] or "site"
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return f"{slug}-" + "".join(secrets.choice(alphabet) for _ in range(8))


def read_access(root: pathlib.Path) -> dict:
    p = root / ACCESS
    return json.loads(p.read_text()) if p.exists() else {}


def read_password(root: pathlib.Path) -> str:
    return str(read_access(root).get("password", "")).strip()


def gate_on(root: pathlib.Path, password: str | None, paths: list[str] | None = None) -> None:
    pw = (password if password is not None else read_password(root) or new_password(root)).strip()
    if not pw:
        raise SystemExit("empty password: the gate would answer 503 everywhere")
    if paths is None:
        paths = read_access(root).get("paths") or []
    if bad := [x for x in paths if not x.startswith("/")]:
        raise SystemExit(f"--paths must start with /: {bad}")

    # Validate both templates before writing anything, so a failure leaves the checkout untouched.
    deploy = root / ".github/workflows/deploy.yml"
    d = deploy.read_text()
    if ACCESS not in d:
        if GATE in d:  # gated the old way: the gate is checked out, its password file not yet
            d = d.replace(f"            {GATE}\n", f"            {GATE}\n            {ACCESS}\n", 1)
        elif d.count(SPARSE_PLAIN) == 1:
            d = d.replace(SPARSE_PLAIN, SPARSE_GATED)
        else:
            raise SystemExit("deploy.yml: sparse-checkout line not found once; nothing changed")
    wr = root / "wrangler.jsonc"
    w = re.sub(r"  // Password gate while.*\n(  // Going public:.*\n)?", "", wr.read_text())
    w = w.replace(f'  "main": "{GATE}",\n', "")
    if ASSETS_GATED not in w:
        if w.count(ASSETS_OPEN) != 1:
            raise SystemExit("wrangler.jsonc: assets block not found once; nothing changed")
        w = w.replace(ASSETS_OPEN, ASSETS_GATED)

    access = {"_why": WHY, "password": pw} | ({"paths": paths} if paths else {})
    (root / ACCESS).write_text(json.dumps(access, indent=2) + "\n")
    shutil.copyfile(pathlib.Path(__file__).with_name("site-gate.js"), root / GATE)
    deploy.write_text(d)
    wr.write_text(w.replace(ASSETS_GATED, WRANGLER_KEYS + ASSETS_GATED, 1))
    set_note(root, NOTE)
    allow_password_in_git(root)
    print(f"gate on: {root} (password in {ACCESS}; gated: {', '.join(paths) if paths else 'whole site'})")


def gate_off(root: pathlib.Path) -> None:
    for rel in (GATE, ACCESS):
        (root / rel).unlink(missing_ok=True)
    wr = root / "wrangler.jsonc"
    w = re.sub(r"  // Password gate while.*\n(  // Going public:.*\n)?", "", wr.read_text())
    w = w.replace(f'  "main": "{GATE}",\n', "").replace(ASSETS_GATED, ASSETS_OPEN)
    wr.write_text(w)
    set_note(root, "")
    print(f"gate off: {root} (deploy.yml keeps the inert sparse-checkout lines)")


def set_note(root: pathlib.Path, note: str) -> None:
    ag = root / "AGENTS.md"
    if not ag.exists():
        return
    lines = ag.read_text().splitlines(keepends=True)
    out, skip = [], False
    for line in lines:
        if line.startswith(NOTE_START):
            skip = True
            continue
        if skip and line.startswith("  "):
            continue
        skip = False
        out.append(line)
    a = "".join(out)
    head = "## Preview and deploy\n\n"
    if note and head in a:
        a = a.replace(head, head + note, 1)
    ag.write_text(a)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["on", "off", "link"])
    ap.add_argument("site", type=pathlib.Path)
    ap.add_argument("url", nargs="?")
    ap.add_argument("--password")
    ap.add_argument("--paths", nargs="*", help="gate only these pages; no value: the whole site")
    a = ap.parse_args()
    if a.action == "on":
        gate_on(a.site, a.password, a.paths)
    elif a.action == "off":
        gate_off(a.site)
    else:
        pw = read_password(a.site)
        if not pw or not a.url:
            raise SystemExit("link needs a gated site and a url")
        u = urllib.parse.urlsplit(a.url)
        query = urllib.parse.urlencode([*urllib.parse.parse_qsl(u.query), ("toegang", pw)])
        print(urllib.parse.urlunsplit((u.scheme, u.netloc, u.path or "/", query, "")))


if __name__ == "__main__":
    main()

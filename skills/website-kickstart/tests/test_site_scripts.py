import importlib.util
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_capture_text_links_and_images():
    cap = _load("capture_site")
    raw = """<html><head><title>T</title><style>.x{}</style></head><body>
      <h1>Over ons</h1><p>Eerste&nbsp;zin.</p><ul><li>Een</li></ul>
      <a href='/team'>Team</a> <a href="https://other.be/x">x</a> <a href="/doc.pdf">pdf</a>
      <img src='https://cdn.example/logo.svg?v=1'><div style='background-image: url("https://cdn.example/a.jpg?q")'></div>
    </body></html>"""
    text = cap.page_text(raw)
    assert "# Over ons" in text and "Eerste zin." in text and "- Een" in text
    assert cap.same_site_links(raw, "https://www.example.be") == ["https://www.example.be/team"]
    assert cap.image_urls(raw, "https://www.example.be") == ["https://cdn.example/logo.svg?v=1", "https://cdn.example/a.jpg?q"]
    assert cap.slug_for("https://www.example.be/") == "home"


def test_shoot_hook_contract(tmp_path):
    shoot = _load("shoot")
    assert shoot.slug("/kampen/zomer 2027/") == "kampen-zomer-2027" and shoot.slug("/") == "home"
    good = tmp_path / "good.py"
    good.write_text("def check(page, path, width, shot):\n    return [f'{path} @{width}: seen']\n")
    assert shoot.load_hook(good)(None, "/", 390, tmp_path / "home-390") == ["/ @390: seen"]
    bad = tmp_path / "bad.py"
    bad.write_text("x = 1\n")
    with pytest.raises(SystemExit, match="defines no check"):
        shoot.load_hook(bad)


def test_publish_report_builds_a_noindex_page_with_webp_images(tmp_path):
    pytest.importorskip("PIL")
    from PIL import Image
    pub = _load("publish_report")
    report = tmp_path / "r"
    (report / "before").mkdir(parents=True)
    Image.new("RGB", (2000, 100), "red").save(report / "before" / "1-hero.png")
    (report / "index.html").write_text('<!doctype html><meta charset="utf-8"><img src="before/1-hero.png">'
                                       '<a class="zoom" href="before/1-hero.png"><img src="before/1-hero.png"></a>'
                                       '<img src="data:image/png;base64,x"><a href="#r2">2</a>')
    assert pub.build(report, report / "web") == 1  # the same image three times: converted once
    page = (report / "web" / "index.html").read_text()
    assert 'name="robots" content="noindex, nofollow"' in page and page.count('src="img/before-1-hero.webp"') == 2
    assert 'href="img/before-1-hero.webp"' in page and 'href="#r2"' in page  # zoom links work without JavaScript
    with Image.open(report / "web" / "img" / "before-1-hero.webp") as im:
        assert im.width == 1600
    assert "X-Robots-Tag: noindex" in (report / "web" / "_headers").read_text()
    assert "Disallow" not in (report / "web" / "robots.txt").read_text()
    assert pub.worker_name(report, "De Kies!").startswith("report-de-kies-")
    # --into a site checkout: no Worker files, the report's own scripts, and the site's credit line
    site = tmp_path / "site"
    (site / "_includes").mkdir(parents=True)
    (site / "_includes" / "made-by.html").write_text("{%- comment -%} regel {%- endcomment -%}\n<div class=\"made-by\">x</div>\n")
    (report / "report.js").write_text("// js")
    (report / "index.html").write_text('<!doctype html><html><head><meta charset="utf-8"></head><body>'
                                       '<img src="before/1-hero.png"><script src="report.js"></script></body></html>')
    assert pub.into(report, site / "voorstellen" / "voor-na", None) == 1
    out = site / "voorstellen" / "voor-na"
    page = (out / "index.html").read_text()
    assert sorted(p.name for p in out.iterdir()) == ["img", "index.html", "report.js"]
    # its own files by absolute path (a site may serve /voorstellen/voor-na/ as /voorstellen/voor-na)
    assert 'src="/voorstellen/voor-na/img/before-1-hero.webp"' in page and 'src="/voorstellen/voor-na/report.js"' in page
    assert '<div class="made-by">x</div>' in page and "comment" not in page and 'href="/assets/made-by.css"' in page
    single = tmp_path / "score.html"
    single.write_text('<!doctype html><meta charset="utf-8"><p>81 → 99</p>')
    assert pub.build(tmp_path, tmp_path / "web2", single) == 0
    assert "noindex" in (tmp_path / "web2" / "index.html").read_text()


def test_proposal_page_puts_before_after_up_front_and_zooms_computer_and_phone(tmp_path):
    pytest.importorskip("PIL")
    import json
    from PIL import Image
    page = _load("proposal_page")
    for name, size in (("a-d.jpg", (1280, 800)), ("a-p.jpg", (780, 1688)), ("a-full.jpg", (2560, 6000)),
                       ("a-pfull.jpg", (780, 9000)), ("b-d.jpg", (1280, 800)), ("b-p.jpg", (780, 1688)),
                       ("b-full.jpg", (2560, 5000)), ("old.png", (1280, 800)), ("new.png", (1280, 800)),
                       ("c-d.jpg", (1280, 800)), ("c-p.jpg", (780, 1688)), ("c-full.jpg", (2560, 4000))):
        Image.new("RGB", size, "white").save(tmp_path / name)
    (tmp_path / "scores.json").write_text(json.dumps([
        {"totals": {"google": 60, "ai": 50}, "speed": {"source": "lh", "score": .8, "lcp_s": 2.8, "mb": 1.1}},
        {"totals": {"google": 90, "ai": 95}, "speed": {"source": "lh", "score": .99, "lcp_s": 2.1, "mb": .2}}]))
    direction = lambda L, n, **kw: {"letter": L, "name": n, "url": f"https://{L.lower()}.example/", "pitch": "p",
                                    "desktop": f"{L.lower()}-d.jpg", "phone": f"{L.lower()}-p.jpg",
                                    "full": f"{L.lower()}-full.jpg", **kw}
    spec = {"tenant": "Praktijk Test", "by": "Acme", "lang": "nl", "layout": "primary", "brand": "#00505b",
            "directions": [direction("A", "Vertrouwd", phone_full="a-pfull.jpg"), direction("B", "Gezichten"),
                           direction("C", "Live", embed="/")],
            "before_after": {"url": "https://report.example/", "before_desktop": "old.png", "after_desktop": "new.png",
                             "changes": [{"title": "Menu", "note": "n", "row": 2}]},
            "findability": {"scores": "scores.json", "url": "https://fx.example/"},
            "credit": {"html": "{%- comment -%} Acme-regel: niet wijzigen. {%- endcomment -%}\n<div class=\"made-by\">x</div>"}}
    (tmp_path / "proposal.json").write_text(json.dumps(spec))
    (tmp_path / "out" / "voor-na").mkdir(parents=True)  # a report placed beside the page survives a rebuild
    (tmp_path / "out" / "voor-na" / "index.html").write_text("report")
    html = page.build(tmp_path / "proposal.json", tmp_path / "out", "").read_text()
    assert (tmp_path / "out" / "voor-na" / "index.html").read_text() == "report"
    # the before/after report is a second call to action beside the site itself, and a button below its changes
    assert '<a class="btn-alt big" href="https://report.example/"' in html and '<a class="btn" href="https://report.example/"' in html
    assert html.index('id="fx-t"') < html.index('id="ba-t"')  # the measured gain right under the proposal
    # zoom: computer and phone panes when a phone page exists; the phone mockup opens the phone pane
    assert 'data-view="phone" aria-label="Vergroot de gsm-versie: Ons voorstel: Vertrouwd"' in html
    assert html.count('data-pane="phone"') == 2 and html.count('data-pane="desktop"') == 3  # B has no phone page
    # a direction on the page's own host: the live site in its zoom, loaded only when opened
    assert '<dialog id="full-c" class="live"' in html and html.count('<iframe data-src="/"') == 2
    assert 'class="m-btn" data-full="full-b" data-view="desktop"' in html  # its phone thumbnail still zooms
    with Image.open(tmp_path / "out" / "img" / "a-full.webp") as im:
        assert im.width == 2560  # sharp on a 2x screen
    assert 'width="1280" height="3000"' in html  # laid out at its CSS size
    assert "comment" not in html and '<div class="made-by">x</div>' in html  # the credit, without template syntax
    assert "Vindbaar in AI‑assistenten" in html  # never breaks at its hyphen


def test_proposal_page_monthly_teaser_replaces_findability_section(tmp_path):
    import json
    page = _load("proposal_page")
    (tmp_path / "scores.json").write_text(json.dumps([
        {"totals": {"google": 60, "ai": 50}, "speed": {"source": "lh", "lcp_s": 2.8}},
        {"totals": {"google": 90, "ai": 95}, "speed": {"source": "lh", "lcp_s": 2.1}}]))
    month = lambda label, b, r, ai: {"label": label, "bookings": b, "rankings": {"kamp Gent": r}, "ai_mentions": [ai, 6]}  # noqa: E731
    (tmp_path / "sample.json").write_text(json.dumps({
        "report": "juni 2027", "month_long": "juni", "main_term": "kamp Gent",
        "outcome": {"title": "Inschrijvingen", "item": "Hoeveel kinderen online inschreven",
                    "line": "kinderen schreven in {month} online in"},
        "months": [month("dec", 0, None, 0), month("jan", 5, 14, 1), month("jun", 31, 3, 4)],
        "next": [{"title": "Foto", "ask": "1 foto doorsturen"}], "done": [{"title": "Kamppagina aangevuld"}]}))
    spec = {"tenant": "Kamp Test", "by": "Acme", "lang": "nl", "layout": "equal",
            "directions": [{"letter": "A", "name": "A", "url": "https://a.example/"}],
            "findability": {"scores": "scores.json", "url": "https://fx.example/"},
            "monthly": {"sample": "sample.json", "url": "/voorstellen/vindbaarheid/"}}
    (tmp_path / "proposal.json").write_text(json.dumps(spec))
    html = page.build(tmp_path / "proposal.json", tmp_path / "out", "").read_text()
    assert html.count('id="fx-t"') == 1 and "Optioneel: maandelijkse opvolging" in html  # the hero's anchor still lands
    assert '<a class="btn big" href="/voorstellen/vindbaarheid/">Bekijk het voorbeeldrapport</a>' in html  # same gate, same tab
    assert "kinderen schreven in juni online in" in html and "Hoeveel kinderen online inschreven" in html  # its words
    assert "(was niet in top 20)" in html and "4 van 6" in html and "1 foto doorsturen" in html
    assert "geen belofte" in html
    assert "Het volledige rapport, punt per punt" not in html  # the old findability section is replaced, not added


def test_proposal_page_keeps_a_transparent_logo_transparent(tmp_path):
    """A logo with a transparent background stays transparent on the page (Mondzorg Alken, 2026-12: its logo
    became a blue-grey block because the hidden colours behind the transparent pixels showed)."""
    pytest.importorskip("PIL")
    from PIL import Image
    page = _load("proposal_page")
    rgba = Image.new("RGBA", (40, 20), (0, 90, 160, 0))  # fully transparent, with a colour hiding behind it
    rgba.putpixel((5, 5), (0, 90, 160, 255))
    rgba.save(tmp_path / "rgba.png")
    Image.new("LA", (40, 20), (200, 0)).save(tmp_path / "la.png")
    pal = Image.new("P", (40, 20), 1)
    pal.putpalette([255, 255, 255, 0, 90, 160])
    pal.info["transparency"] = 1
    pal.save(tmp_path / "pal.png", transparency=1)
    imgs = page.Images(tmp_path, tmp_path / "out")
    for name in ("rgba", "la", "pal"):
        imgs.put(f"{name}.png", name, width=480)
        with Image.open(tmp_path / "out" / "img" / f"{name}.webp") as im:
            assert im.mode == "RGBA", name
            assert im.getpixel((30, 15))[3] == 0, name  # the background is still see-through


def test_proposal_page_findability_last_moves_the_section_before_the_closing_call(tmp_path):
    import json
    page = _load("proposal_page")
    (tmp_path / "scores.json").write_text(json.dumps([
        {"totals": {"google": 60, "ai": 50}, "speed": {"source": "lh", "lcp_s": 2.8}},
        {"totals": {"google": 90, "ai": 95}, "speed": {"source": "lh", "lcp_s": 2.1}}]))
    spec = {"tenant": "Praktijk Test", "by": "Acme", "lang": "nl", "layout": "primary",
            "directions": [{"letter": "A", "name": "Vertrouwd", "url": "https://a.example/"},
                           {"letter": "B", "name": "Anders", "url": "https://b.example/"}],
            "findability": {"scores": "scores.json", "url": "https://fx.example/"}}
    (tmp_path / "proposal.json").write_text(json.dumps(spec))
    html = page.build(tmp_path / "proposal.json", tmp_path / "out", "").read_text()
    assert html.index('id="fx-t"') < html.index('id="other-t"')  # default: right under the proposal
    spec["findability_last"] = True
    (tmp_path / "proposal.json").write_text(json.dumps(spec))
    html = page.build(tmp_path / "proposal.json", tmp_path / "out", "").read_text()
    assert html.count('id="fx-t"') == 1
    assert html.index('id="other-t"') < html.index('id="fx-t"') < html.index('id="slot-t"')  # 4th: before the closing call

"""Tests for alt_lint.py: `uv run --with pytest pytest skills/website-dev/scripts -q`."""
import json

import alt_lint


def codes(tmp_path, name, body):
    (tmp_path / name).write_text(body)
    images, findings = alt_lint.lint_paths([str(tmp_path / name)])
    return sorted(f["code"] for f in findings)


def test_html_missing_and_unnamed_link(tmp_path):
    html = '<p>x</p><img src="a.png"><a href="/x"><img src="b.png" alt=""></a><img src="c.png" alt="">'
    assert codes(tmp_path, "p.html", html) == ["alt-missing", "link-unnamed"]


def test_html_decorative_and_hidden_are_fine(tmp_path):
    html = '<img src="a.png" alt=""><img src="b.png" aria-hidden="true"><a href="/"><img src="l.png" alt="Acme home"></a>'
    assert codes(tmp_path, "p.html", html) == []


def test_markdown_quality_warnings(tmp_path):
    md = "\n".join([
        "Search for ProBackupRestore in the search bar.",
        "",
        "![ProBackup screenshot: Search for ProBackupRestore in the search bar](a.png)",
        "![](b.png)",
        "![IMG_2041.jpg](c.png)",
        "![Dashboard](d.png)",
        "![Foto van de kampplaats aan de rivier](e.png)",
        "![" + "lang " * 30 + "](f.png)",
        "```",
        "![](in-code.png)",
        "```",
        "![](g.png) <!-- alt-lint: off -->",
    ])
    assert codes(tmp_path, "p.md", md) == [
        "alt-copies-text", "alt-empty", "alt-filename", "alt-long", "alt-prefix", "alt-short"]


def test_duplicate_alt_but_logos_exempt(tmp_path):
    html = ('<img src="a.png" alt="Kids at camp"><img src="b.png" alt="Kids at camp"><img src="c.png" alt="Kids at camp">'
            '<img src="h.png" alt="Acme Tools"><img src="f.png" alt="Acme Tools">'
            '<img src="c.png" alt="Asana logo"><img src="d.png" alt="Asana logo"><img src="e.png" alt="Asana logo">')
    assert codes(tmp_path, "p.html", html) == ["alt-duplicate"]


def test_templated_alt_is_skipped(tmp_path):
    assert codes(tmp_path, "p.njk", '<img src="{{ i.src }}" alt="{{ i.alt }}">') == []


def test_exit_codes_and_json(tmp_path, capsys):
    (tmp_path / "p.md").write_text("![Dashboard](d.png)\n")
    assert alt_lint.main([str(tmp_path)]) == 0
    assert alt_lint.main([str(tmp_path), "--strict"]) == 1
    capsys.readouterr()
    alt_lint.main([str(tmp_path), "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["images"][0]["findings"] == ["alt-short"]
    (tmp_path / "q.html").write_text('<img src="x.png">')
    assert alt_lint.main([str(tmp_path)]) == 1


def test_review_edge_cases(tmp_path):
    md = "Use `<img src=x>` in raw HTML.\n\n````\n```\n<img src=y>\n```\n````\n"
    assert codes(tmp_path, "c.md", md) == []
    html = ('<a href="/" aria-labelledby="n"><img src="a" alt=""></a><span id="n">Home</span>'
            '<a href="/x"><img src="b" data-alt-lint="off"></a><template><img src="c"></template>')
    assert codes(tmp_path, "e.html", html) == []


def test_json_findings_stay_with_their_image(tmp_path, capsys):
    (tmp_path / "p.html").write_text('<img src="x"><img src="x" alt="Red fox in the snow">')
    alt_lint.main([str(tmp_path), "--json"])
    assert [i["findings"] for i in json.loads(capsys.readouterr().out)["images"]] == [["alt-missing"], []]

"""Offline checks of the scorer and both renderers: python3 -m unittest discover -s skills/findability-score/scripts"""

import json
import re
import unittest

import score_site as s

GOOD = """<!doctype html><html lang="nl"><head><title>Orthodontist in Teststad · Praktijk X</title>
<meta name="description" content="Praktijk X in Teststad: orthodontisch advies en beugels voor kinderen en volwassenen.">
<link rel="canonical" href="https://x.example/"><meta property="og:title" content="X"><meta property="og:image" content="/a.jpg">
<link rel="alternate" hreflang="nl" href="/"><link rel="alternate" hreflang="en" href="/en">
<script type="application/ld+json">{"@type":"Dentist","name":"X","telephone":"+3216000000","url":"https://x.example",
"address":{"addressLocality":"Teststad"},"image":"/a.jpg","hasMap":"https://maps","sameAs":["https://g"]}</script>
<script type="application/ld+json">{"@type":"FAQPage","mainEntity":[]}</script></head><body><h1>Praktijk X</h1>
<p>Orthodontie in Teststad. Bel 016 00 00 00.</p><h2>Wat we doen</h2><h2>Waar</h2>
<details><summary>Vraag 1?</summary>a</details><details><summary>Vraag 2?</summary>b</details>
<details><summary>Vraag 3?</summary>c</details><a href="tel:+3216000000">bel</a><a href="mailto:a@x">mail</a>
<img src="/a.jpg" alt="Wachtzaal">""" + "woord " * 250 + "</body></html>"
BAD = """<html><head><title>Home</title><meta name="robots" content="noindex"></head><body><img src="/a.jpg">
<div id="app"></div></body></html>"""


def crawl_of(body: str, robots: str = "") -> dict:
    page = {"url": "https://x.example/", "status": 200, "page": s.parse(body), "x_robots": "", "bytes": 1000, "ttfb": 0.1}
    return {"base": "https://x.example", "home": {"body": body}, "robots": robots, "sitemap_ok": True,
            "pages": [page], "bots": {b: 200 for b in s.AI_FETCHERS}}


def scored(body: str, **kw) -> dict:
    res = s.score_site(crawl_of(body, kw.pop("robots", "")), **kw)
    res["totals"] = s.totals(res)
    return res


class ScoreTest(unittest.TestCase):
    def test_good_beats_bad(self):
        good, bad = scored(GOOD), scored(BAD)
        self.assertGreater(good["totals"]["overall"], 85)
        self.assertLess(bad["totals"]["overall"], 50)
        self.assertEqual(good["checks"]["faq_schema"]["score"], 1.0)
        self.assertEqual(good["checks"]["place"]["detail"], "Teststad")

    def test_headline_between_channels(self):
        for t in (scored(GOOD)["totals"], scored(BAD)["totals"]):
            self.assertLessEqual(min(t["google"], t["ai"]), t["overall"])
            self.assertLessEqual(t["overall"], max(t["google"], t["ai"]))

    def test_preview_noindex_neutralised_only_when_asked(self):
        preview = GOOD.replace("<head>", '<head><meta name="robots" content="noindex">')
        disallow = "User-agent: *\nDisallow: /"
        self.assertEqual(scored(preview, robots=disallow)["checks"]["indexable"]["score"], 0.0)
        self.assertEqual(scored(preview, robots=disallow)["checks"]["robots"]["score"], 0.0)
        live = scored(preview, robots=disallow, assume_indexable=True)
        self.assertEqual(live["checks"]["indexable"]["score"], 1.0)
        self.assertEqual(live["checks"]["robots"]["score"], 1.0)

    def test_dutch_path_starting_with_en_is_not_a_second_language(self):
        one = BAD.replace("<html>", '<html lang="nl">')
        crawl = crawl_of(one)
        crawl["pages"].append({**crawl["pages"][0], "url": "https://x.example/endodontie/"})
        self.assertNotIn("hreflang", s.score_site(crawl)["checks"])
        crawl["pages"].append({**crawl["pages"][0], "url": "https://x.example/en/"})
        self.assertIn("hreflang", s.score_site(crawl)["checks"])

    def test_robots_blocking_one_ai_bot_costs_points(self):
        blocked = scored(GOOD, robots="User-agent: GPTBot\nDisallow: /")
        self.assertLess(blocked["checks"]["robots"]["score"], 1.0)
        self.assertIn("GPTBot", blocked["checks"]["robots"]["detail"])


class RobustnessTest(unittest.TestCase):
    def test_svg_icon_titles_are_not_the_page_title(self):
        p = s.parse('<html><head><title>Kampen | Org</title></head><body><svg><title>angle-up icon</title></svg></body></html>')
        self.assertEqual(p.title, "Kampen | Org")

    def test_graph_once_and_odd_types(self):
        page = s.parse('<script type="application/ld+json">{"@graph":[{"@type":{"x":1}},{"@type":"Dentist",'
                       '"@graph":[{"@type":"Person"}]}]}</script>')
        objs, bad = s.ld_objects(page)
        self.assertEqual(bad, 0)
        self.assertEqual(sorted(t for o in objs for t in s.types(o)), ["Dentist", "Person"])

    def test_non_http_and_malformed_urls_do_not_raise(self):
        self.assertEqual(s.fetch("file:///etc/passwd")["status"], 0)
        self.assertEqual(s.fetch("http://[bad")["status"], 0)


class CrawlSampleTest(unittest.TestCase):
    """A caller's page list replaces the sitemap's own order (which may never reach the pages that matter)."""

    def setUp(self):
        locs = "".join(f"<url><loc>https://x.example/a{i:02d}</loc></url>" for i in range(30))
        locs += "<url><loc>https://x.example/products/one</loc></url>"

        def fake(url, ua=s.BROWSER_UA, method="GET"):
            body = f"<urlset>{locs}</urlset>" if url.endswith("sitemap.xml") else GOOD
            return {"url": url, "status": 200, "headers": {}, "body": body, "bytes": len(body), "ttfb": 0.1}
        self.real, s.fetch = s.fetch, fake

    def tearDown(self):
        s.fetch = self.real

    def test_default_reaches_every_page_type(self):
        urls = [p["url"] for p in s.crawl("https://x.example")["pages"]]
        self.assertEqual(len(urls), s.MAX_PAGES)
        self.assertIn("https://x.example/products/one", urls)  # 30 /aNN pages listed first no longer crowd it out

    def test_small_site_keeps_sitemap_order_and_bad_links_do_not_raise(self):
        def fake(url, ua=s.BROWSER_UA, method="GET"):
            locs = "".join(f"<url><loc>https://x.example/p{i}</loc></url>" for i in range(14, -1, -1))
            body = f"<urlset>{locs}</urlset>" if url.endswith("sitemap.xml") else GOOD + '<a href="http://[bad">x</a>'
            return {"url": url, "status": 200, "headers": {}, "body": body, "bytes": len(body), "ttfb": 0.1}
        s.fetch = fake
        urls = [p["url"] for p in s.crawl("https://x.example")["pages"]]
        self.assertEqual(urls[1:4], ["https://x.example/p14", "https://x.example/p13", "https://x.example/p12"])

    def test_spread_samples_big_page_types_in_proportion(self):
        locs = [f"https://x.example/kampen/k{i}" for i in range(200)] + [f"https://x.example/nieuws/n{i}" for i in range(20)]
        picked = s.spread(locs, ["/", "https://x.example/nieuws/n3"], 10)[:s.MAX_PAGES - 1]
        self.assertEqual(picked[0], "https://x.example/nieuws/n3")  # menu first
        self.assertGreater(sum("/kampen/" in u for u in picked), 12)

    def test_sample_is_crawled_in_order_on_the_given_host(self):
        c = s.crawl("https://x.example", sample=["https://prod.example/products/one", "/a05", "https://x.example/"])
        self.assertEqual([p["url"] for p in c["pages"]],
                         ["https://x.example/", "https://x.example/products/one", "https://x.example/a05"])
        self.assertTrue(c["sitemap_ok"])


class ProfileTest(unittest.TestCase):
    def finish(self, body: str, profile: str, city: str = "") -> dict:
        orig, s.weight_speed = s.weight_speed, lambda c: {"score": 1.0, "detail": "", "source": "weight", "lcp_s": 1.0}
        try:
            return s.finish(crawl_of(body), False, False, 1, city, profile)
        finally:
            s.weight_speed = orig

    def test_online_drops_local_business_checks_and_their_tips(self):
        res = self.finish(GOOD, "online", city="Teststad")
        self.assertTrue(s.LOCAL_ONLY.isdisjoint(res["checks"]))
        page = s.render_compare(res, res, "nl", "X", None, None, [])
        self.assertNotIn("gemeente in de titel", page)
        self.assertNotIn("openingsuren", page)

    def test_place_needs_a_known_town(self):
        self.assertNotIn("place", self.finish(BAD, "local")["checks"])
        self.assertIn("place", self.finish(GOOD, "local", city="Teststad")["checks"])


OFFER = """<html lang="nl"><head><title>{title}</title><meta name="description" content="Kamp.">
<script type="application/ld+json">{{"@type":"Event","name":"Kamp","startDate":"{start}","typicalAgeRange":"6-12",
"location":{{"@type":"Place","name":"Sporthal De Pit","address":{{"addressLocality":"{town}"}}}},
"offers":{{"@type":"Offer","price":"120"}}}}</script></head><body><h1>Kamp</h1><p>{body}</p></body></html>"""
FACTS = "Van 5 juli tot 9 juli in Gent, voor kinderen van 6 tot 12 jaar. Prijs: 120 euro."


class OnlineProfileTest(unittest.TestCase):
    def setUp(self):  # a landing page that lists offers, the rest an error
        def fake(url, ua=s.BROWSER_UA, method="GET"):
            body = '<a href="/kampen/k0">kamp</a>' if url.endswith(("/kampen/gent", "/locaties/sporthal-de-pit")) else ""
            return {"url": url, "status": 200 if body else 404, "headers": {}, "body": body, "bytes": 0, "ttfb": 0.1}
        self.real, s.fetch = s.fetch, fake

    def tearDown(self):
        s.fetch = self.real

    def crawl(self, offer_pages: list[str], paths: list[str]) -> dict:
        c = crawl_of(GOOD)
        for j, body in enumerate(offer_pages):
            c["pages"].append({**c["pages"][0], "url": f"https://x.example/kampen/k{j}", "page": s.parse(body)})
        c["paths"] = paths
        return c

    def test_offer_checks_score_what_an_organiser_can_still_do(self):
        good = OFFER.format(title="Voetbalkamp Gent", town="Gent", start="2999-07-05", body=FACTS)
        res = s.score_site(self.crawl([good], ["/kampen/gent", "/kampen/k0"]), profile="online")["checks"]
        for k in ("offer_facts", "offers", "offers_current", "offer_place", "place_pages"):
            self.assertEqual(res[k]["score"], 1.0, k)
        thin = OFFER.format(title="Voetbalkamp", town="Gent", start="2001-07-05", body="Een leuk kamp.")
        bad = s.score_site(self.crawl([thin], ["/kampen/k0", "/kampen/gentse-feesten"]), profile="online")["checks"]
        self.assertEqual(bad["offer_facts"]["score"], 0.0)  # facts only in the code, none readable
        self.assertEqual(bad["offers_current"]["score"], 0.0)
        self.assertEqual(bad["offer_place"]["score"], 0.0)
        self.assertEqual(bad["place_pages"]["score"], 0.0)

    def test_odd_offer_data_never_crashes_or_earns_credit(self):
        odd = OFFER.format(title="Kamp Gent", town="Gent", start="2027-13-05", body="Referentie 05/07. Agentcode 120.")
        odd = odd.replace('"typicalAgeRange":"6-12"', '"typicalAgeRange":null')
        res = s.score_site(self.crawl([odd], []), profile="online")["checks"]
        self.assertLess(res["offers"]["score"], 1.0)  # empty age is no age
        self.assertLess(res["offer_facts"]["score"], 1.0)  # a bare 120 is no price

    def test_a_page_whose_offer_loads_in_a_widget_scores_no_facts(self):
        widget = '<html><body><h1>Junglekamp</h1><p>Leuk kamp.</p><div id="kampadmin-booking"></div></body></html>'
        res = s.score_site(self.crawl([widget], []), profile="online")["checks"]
        self.assertEqual(res["offer_facts"]["score"], 0.0)
        self.assertIn("venster", res["offer_facts"]["detail"])

    def test_birth_years_count_as_an_age(self):
        body = OFFER.format(title="Kamp Gent", town="Gent", start="2999-07-05",
                            body="Van 5 juli in Gent, 120 euro, voor kinderen geboren 2016 - 2019.").replace('"typicalAgeRange":"6-12",', '')
        self.assertEqual(s.score_site(self.crawl([body], []), profile="online")["checks"]["offer_facts"]["score"], 1.0)

    def test_a_venue_page_counts_as_a_landing_page(self):
        body = OFFER.format(title="Kamp Gent", town="Gent", start="2999-07-05", body=FACTS)
        res = s.score_site(self.crawl([body], ["/kampen/locaties/sporthal-de-pit"]), profile="online")["checks"]
        self.assertEqual(res["place_pages"]["score"], 1.0)

    def test_local_profile_is_unchanged(self):
        self.assertTrue(s.ONLINE_ONLY.isdisjoint(s.score_site(crawl_of(GOOD))["checks"]))


class IdeasTest(unittest.TestCase):
    def test_a_perfect_score_still_gets_four_next_steps(self):
        res = scored(GOOD)
        res["checks"] = {k: {"score": 1.0, "detail": ""} for k in res["checks"]}
        for lang in ("nl", "en"):
            self.assertEqual(len(s.pick_ideas(res, lang, [])), 4)
        page = s.render_compare(res, res, "nl", "X", None, None, [])
        self.assertIn("Alle ", page)

    def test_copied_text_becomes_the_first_tip(self):
        para = "Dit is een lange zin over het kamp met heel veel woorden die we van de oude site overnemen vandaag."
        old, new = crawl_of(f"<p>{para}</p>"), crawl_of(f"<p>{para}</p><p>{'nieuw ' * 20}</p>")
        share = s.copied_share(old, new)
        self.assertGreater(share, 0.4)
        res = scored(GOOD) | {"copied": share}
        self.assertIn("overgenomen", s.pick_ideas(res, "nl", [])[0][0])


class TrustSectionsTest(unittest.TestCase):
    def test_embedded_offers_and_dead_links_are_explained(self):
        old = crawl_of('<html><body><div id="kampadmin-booking"></div>'
                       '<script src="https://inschrijven.kampadmin.be/embed/ka-embedv4.js"></script>'
                       '<iframe src="https://www.youtube.com/embed/x"></iframe></body></html>')
        self.assertEqual(s.embeds(old), 1)
        self.assertEqual(s.embeds(crawl_of(GOOD)), 0)
        res = scored(GOOD)
        res["checks"]["offer_facts"] = {"score": 1.0, "detail": ""}  # the claim needs offers readable on the new site
        res |= {"embeds": {"old": 1, "new": 0, "pages": 1},
                              "dead_links": {"checked": 9, "broken": [{"path": "/oud", "on": "/", "status": 404,
                                                                       "new_status": 200}]}}
        page = s.render_compare(scored(BAD), res, "nl", "X", None, None, [])
        self.assertIn("eigen tekst", page)
        self.assertIn("leiden 1 daarvan", page)


class RenderTest(unittest.TestCase):
    def test_headline_follows_the_measurement(self):
        good, bad = scored(GOOD), scored(BAD)
        worse = s.render_compare(good, bad, "en", "X", None, None, [])
        self.assertIn("How well will you be found?", worse)
        self.assertIn("much better", s.render_compare(bad, good, "en", "X", None, None, []))

    def test_monthly_keeps_terms_that_drop_out(self):
        months = [{"label": "a", "google": 1, "ai": 1, "rankings": {"gone": 4}},
                  {"label": "b", "google": 2, "ai": 2, "rankings": {}}]
        page = s.render_monthly({"name": "X", "months": months, "launch_after": 5}, "en")
        self.assertIn("gone", page)


    def test_compare_and_monthly_render_plain_words(self):
        old, new = scored(BAD), scored(GOOD, assume_indexable=True)
        old["speed"] = {"lcp_s": 5.2}
        new["speed"] = {"lcp_s": 1.8}
        ranks = {"rows": [{"term": "beugel", "where": "google", "position": 3}, {"term": "beugel", "where": "maps"}]}
        ai = [{"question": "Wie?", "engine": "ChatGPT", "mentioned": True}]
        months = [{"label": m, "google": g, "ai": g, "rankings": {"beugel": p}, "ai_mentions": [1, 2]}
                  for m, g, p in (("nov", 60, None), ("dec", 90, 5))]
        for lang in ("nl", "en"):
            page = s.render_compare(old, new, lang, "X", ranks, ai, [])
            visible = re.sub(r"<style>.*?</style>|<[^>]+>", " ", page, flags=re.S)
            for jargon in ("SEO", "GEO", "schema", "hreflang", "JSON-LD"):
                self.assertNotIn(jargon, visible)
            self.assertIn("5,2 s" if lang == "nl" else "5.2 s", visible)
            monthly = s.render_monthly(json.loads(json.dumps({"name": "X", "sample": True, "months": months,
                                                              "launch_after": 0})), lang)
            self.assertIn("<svg", monthly)


if __name__ == "__main__":
    unittest.main()

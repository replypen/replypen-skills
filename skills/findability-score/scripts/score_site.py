#!/usr/bin/env python3
"""How well will a website be found in Google and in AI assistants? Old vs new, in plain words.

    python3 score_site.py compare https://old.example https://new.example --lang nl --name "Organisatie X" \\
        --out report.html [--assume-indexable new] [--lighthouse] [--rankings r.json] [--ai-answers a.json] [--ideas i.json]
    python3 score_site.py score https://site.example --json site.json [--assume-indexable]
    python3 score_site.py monthly history.json --lang nl --out monthly.html

Deterministic checks only (fetch + parse, no LLM): the same site gives the same score. Stdlib only; `--lighthouse`
shells out to `pnpm dlx lighthouse` + local Chrome for mobile speed. See ../SKILL.md for what each part means.
"""

from __future__ import annotations

import argparse
import gzip
import html
import json
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.robotparser
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

# A current Safari string: SiteGround-style bot filters drop an outdated "Chrome/131" one (a SiteGround site scored 10/100 instead of 81, 2026-12)
BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Safari/605.1.15 findability-score/1.0"
# User agents the big answer engines and search engines crawl with (robots.txt names + a realistic UA string).
AI_FETCHERS = {
    "GPTBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.2; +https://openai.com/gptbot)",
    "OAI-SearchBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; OAI-SearchBot/1.0; +https://openai.com/searchbot)",
    "ClaudeBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; ClaudeBot/1.0; +claudebot@anthropic.com)",
    "PerplexityBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; PerplexityBot/1.0; +https://perplexity.ai/perplexitybot)",
}
ROBOTS_AGENTS = ["Googlebot", "Bingbot", "Google-Extended", "Applebot", *AI_FETCHERS]
BUSINESS_TYPES = {"LocalBusiness", "Dentist", "MedicalBusiness", "MedicalClinic", "Physician", "MedicalOrganization",
                  "Organization", "ProfessionalService", "HealthAndBeautyBusiness", "SportsActivityLocation",
                  "EducationalOrganization", "Corporation", "LodgingBusiness", "TouristAttraction",
                  "SportsOrganization", "SportsClub", "SportsTeam", "NGO", "ChildCare", "SummerCamp", "Campground"}
BUSINESS_FIELDS = ["name", "address", "telephone", "url", "openingHoursSpecification", "geo", "image", "sameAs"]
MAX_PAGES = 20
# Checks for a business at one address. Profile "online" (an organisation active in many places, e.g. a camp
# organiser) drops them, as findability-service does; "place" also drops when no town is known.
LOCAL_ONLY = {"nap", "place", "schema_fields"}
# Checks only for profile "online": what an organisation with offers in many places can still do (each offer with its
# date, place and price; the town in each offer's title; its own summary and questions per page; reviews; profiles).
ONLINE_ONLY = {"offer_facts", "offers", "offers_current", "offer_place", "place_pages", "profiles"}
# FAQ rich results ended (Google, 7 May 2026): the markup earns an organiser nothing visible any more
ONLINE_NA = LOCAL_ONLY | {"faq_schema"}
MONTHS_ALL = {"nl": "januari februari maart april mei juni juli augustus september oktober november december",
              "en": "january february march april may june july august september october november december",
              "fr": "janvier février mars avril mai juin juillet août septembre octobre novembre décembre"}
PRICE_ONLY = {"Product", "Service", "SoftwareApplication"}  # an offer without a date or a place of its own
TIMEOUT = 20


# --- fetching -------------------------------------------------------------------------------------------------------


def fetch(url: str, ua: str = BROWSER_UA, method: str = "GET") -> dict:
    """{'url' (after redirects), 'status' (0 = no answer), 'headers', 'body', 'bytes', 'ttfb'}; never raises.
    A busy answer (429/503) is retried after a pause: a host that rate-limits is not a broken site (17 of 20 pages
    scored as errors on one, 2026-12)."""
    for pause in (2, 5, 10):
        r = fetch_once(url, ua, method)
        if r["status"] not in (429, 503):
            return r
        wait = r["headers"].get("retry-after", "")
        time.sleep(min(int(wait), 15) if wait.isdigit() else pause)
    return fetch_once(url, ua, method)


def fetch_once(url: str, ua: str = BROWSER_UA, method: str = "GET") -> dict:
    t0 = time.monotonic()
    try:
        if urlparse(url).scheme not in ("http", "https"):
            raise ValueError(f"not http(s): {url[:80]}")
        req = Request(url, method=method, headers={"User-Agent": ua, "Accept-Language": "nl,en;q=0.8"})
        with urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310 - scheme checked above
            first = r.read(1)
            ttfb = time.monotonic() - t0
            raw = first + (r.read(3_000_000) if method == "GET" else b"")
            enc = (r.headers.get("Content-Encoding") or "").lower()
            try:  # some hosts compress whatever the request asked for (a gzip body scored a site 45 instead of 71)
                raw = gzip.decompress(raw) if "gzip" in enc else zlib.decompress(raw) if "deflate" in enc else raw
            except (OSError, zlib.error, EOFError):
                pass
            try:
                body = raw.decode(r.headers.get_content_charset() or "utf-8", "replace")
            except LookupError:  # unknown charset name
                body = raw.decode("utf-8", "replace")
            return {"url": r.url, "status": r.status, "headers": {k.lower(): v for k, v in r.headers.items()},
                    "body": body, "bytes": len(raw), "ttfb": ttfb}
    except HTTPError as e:
        return {"url": url, "status": e.code, "headers": {k.lower(): v for k, v in (e.headers or {}).items()},
                "body": "", "bytes": 0, "ttfb": time.monotonic() - t0}
    except (URLError, OSError, ValueError) as e:
        return {"url": url, "status": 0, "headers": {}, "body": "", "bytes": 0, "ttfb": 0, "error": str(e)}


class Page(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lang = ""
        self.title = ""
        self.meta: dict[str, str] = {}
        self.canonical = ""
        self.hreflang: dict[str, str] = {}
        self.h1 = 0
        self.headings: list[str] = []
        self.imgs: list[dict] = []
        self.links: list[str] = []
        self.ld: list[str] = []
        self.summaries = 0
        self.frames: list[str] = []  # iframe and script sources: content another site loads into this page
        self.accordions = 0  # CMS accordion items (class accordion / faq-item): an FAQ without <details>
        self.text: list[str] = []
        self._stack: list[str] = []
        self._ld = False
        self._cap: str | None = None
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "html":
            self.lang = a.get("lang", "")
        elif tag == "meta":
            key = (a.get("name") or a.get("property") or "").lower()
            if key:
                self.meta[key] = a.get("content", "")
        elif tag == "link":
            rel = a.get("rel", "").lower().split()
            if "canonical" in rel:
                self.canonical = a.get("href", "")
            if "alternate" in rel and a.get("hreflang"):
                self.hreflang[a["hreflang"].lower()] = a.get("href", "")
        elif tag == "img":
            self.imgs.append(a)
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])
        elif tag == "script" and "ld+json" in a.get("type", ""):
            self._ld = True
            self._buf = []
        elif tag == "summary":
            self.summaries += 1
        elif tag == "iframe" and a.get("src"):
            self.frames.append(a["src"])
        if a.get("id") in EMBED_SLOTS:  # the spot a booking widget fills in later: its text is not this page's
            self.frames.append("#" + a["id"])
        if re.search(r"(^|\s)(accordion|accordion-item|faq-item|faq-question)(\s|$)", a.get("class", "")):
            self.accordions += 1
        if tag in ("title", "h1", "h2", "h3"):
            self._cap, self._buf = tag, []
            if tag == "h1":
                self.h1 += 1
        if tag not in ("meta", "link", "img", "br", "hr", "input", "source"):
            self._stack.append(tag)

    def handle_endtag(self, tag):
        if tag == "script" and self._ld:
            self.ld.append("".join(self._buf))
            self._ld = False
        if tag == self._cap:
            txt = " ".join("".join(self._buf).split())
            if tag == "title":
                # the first <title> outside <svg>: inline icons carry their own <title> ("angle-up icon")
                if not self.title and "svg" not in self._stack:
                    self.title = txt
            else:
                self.headings.append(txt)
            self._cap = None
        if tag in self._stack:
            while self._stack and self._stack.pop() != tag:
                pass

    def handle_data(self, data):
        if self._ld or self._cap:
            self._buf.append(data)
        if not any(t in self.SKIP for t in self._stack):
            self.text.append(data)

    @property
    def words(self) -> list[str]:
        return " ".join(self.text).split()


def parse(body: str) -> Page:
    p = Page()
    try:
        p.feed(body)
    except Exception:  # noqa: BLE001 - a broken page scores low, it must not crash the run
        pass
    return p


def ld_objects(page: Page) -> tuple[list[dict], int]:
    """All JSON-LD objects (flattening @graph) and the number of blocks that failed to parse."""
    objs, bad = [], 0
    for raw in page.ld:
        try:
            data = json.loads(raw)
        except ValueError:
            bad += 1
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            o = stack.pop()
            if isinstance(o, dict):
                objs.append(o)
                stack.extend(v for v in o.values() if isinstance(v, dict))  # @graph is a list: covered below
                stack.extend(x for v in o.values() if isinstance(v, list) for x in v if isinstance(x, dict))
    return objs, bad


def types(o: dict) -> set[str]:
    t = o.get("@type", [])
    return {x for x in (t if isinstance(t, list) else [t]) if isinstance(x, str)}


# --- crawl ----------------------------------------------------------------------------------------------------------


def crawl(base: str, sample: list[str] | None = None) -> dict:
    """Home page + up to MAX_PAGES - 1 more: `sample` in the caller's order (e.g. pages linked from the menu first),
    else the sitemap in its own order, else the home page's links. URLs are moved onto the host being scored."""
    base = base.rstrip("/")
    host = urlparse(base).netloc
    home = fetch(base + "/")
    if home["status"] == 200:  # follow a bare-domain → www (or http → https) redirect for everything else
        final = urlparse(home["url"])
        base, host = f"{final.scheme}://{final.netloc}", final.netloc
    robots_txt = fetch(base + "/robots.txt")
    robots = robots_txt["body"] if robots_txt["status"] == 200 else ""
    sitemap_urls = re.findall(r"(?im)^sitemap:\s*(\S+)", robots) or [base + "/sitemap.xml"]
    locs: list[str] = []
    sitemap_ok = False
    for sm in sitemap_urls[:3]:
        r = fetch(rebase(sm, base))
        found = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", r["body"]) if r["status"] == 200 else []
        if found:
            sitemap_ok = True
            for loc in found:  # one level of sitemap index
                if loc.endswith(".xml"):
                    sub = fetch(rebase(loc, base))
                    locs += re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", sub["body"])
                else:
                    locs.append(loc)
    urls = [base + "/"]
    if sample:
        candidates = [rebase(u, base) for u in sample]
    else:
        menu = [u for u in (join(base + "/", h) for h in parse(home["body"]).links) if u]
        mapped = [rebase(u, base) for u in locs]
        # a site that fits in the sample keeps the sitemap's order (scores of small sites stay as they were)
        candidates = (spread(mapped, menu, MAX_PAGES // 2) if len(mapped) >= MAX_PAGES else mapped) or menu
    for u in candidates:
        u = u.split("#")[0]
        if urlparse(u).netloc == host and u not in urls and not re.search(r"\.(pdf|jpe?g|png|zip|xml)$", u, re.I):
            urls.append(u)
    urls = urls[:MAX_PAGES]
    with ThreadPoolExecutor(8) as ex:
        fetched = list(ex.map(fetch, urls))
    with ThreadPoolExecutor(4) as ex:
        bots = dict(zip(AI_FETCHERS, ex.map(lambda ua: fetch(base + "/", ua)["status"], AI_FETCHERS.values())))
    pages = []
    for r in fetched:
        p = parse(r["body"])
        pages.append({"url": r["url"], "status": r["status"], "page": p,
                      "x_robots": r["headers"].get("x-robots-tag", ""), "bytes": r["bytes"], "ttfb": r["ttfb"]})
    return {"base": base, "home": home, "robots": robots, "sitemap_ok": sitemap_ok, "pages": pages, "bots": bots,
            "paths": sorted({urlparse(u).path for u in locs})}


def join(base: str, href: str) -> str:
    """urljoin that returns "" for a malformed link (http://[bad) instead of raising."""
    try:
        return urljoin(base, href)
    except ValueError:
        return ""


def spread(locs: list[str], menu: list[str], menu_cap: int) -> list[str]:
    """Sitemap URLs to score: up to `menu_cap` the home page links to, then one per page type (path minus its last
    segment: /kampen/<slug> and /kampen/locaties/<slug> are two types) in turn. In file order the first 20 were all
    menu pages on a 3,500-URL site whose 2,400 offer pages never scored (Heyo 2026-12)."""
    def key(u: str) -> str:
        return urlparse(u).path.rstrip("/")
    by_path = {key(u): u for u in reversed(locs)}
    first = list(dict.fromkeys(by_path[key(u)] for u in menu if key(u) in by_path))[:menu_cap]
    groups: dict[str, list[str]] = {}
    for u in locs:
        if u not in first:
            groups.setdefault(key(u).rsplit("/", 1)[0], []).append(u)
    # slots per type in proportion to its size (at least one, biggest first), each from its middle: a sitemap often
    # lists a type's overviews before its thousands of offer pages
    order = [middle_first(g) for g in sorted(groups.values(), key=len, reverse=True)]
    slots, total = MAX_PAGES - 1 - len(first), sum(map(len, order))
    out, taken = list(first), [0] * len(order)
    for j, g in enumerate(order):
        n = min(len(g), max(1, round(slots * len(g) / total)), slots - (len(out) - len(first)))
        out += g[:n]
        taken[j] = n
    i = 0  # then the rest breadth first, as fallback when pages fail or the caller wants more
    while len(out) < len(first) + total:
        out += [g[taken[j] + i] for j, g in enumerate(order) if taken[j] + i < len(g)]
        i += 1
    return out


def middle_first(xs: list) -> list:
    """[a b c d e] -> c, then the middles of each half: spread over the list, deterministic."""
    out, spans = [], [(0, len(xs))]
    while spans:
        lo, hi = spans.pop(0)
        if lo < hi:
            mid = (lo + hi) // 2
            out.append(xs[mid])
            spans += [(lo, mid), (mid + 1, hi)]
    return out


def rebase(url: str, base: str) -> str:
    """Sitemaps of a preview often name the production host: score the host we were given."""
    u, b = urlparse(url), urlparse(base)
    return u._replace(scheme=b.scheme, netloc=b.netloc).geturl()


# --- checks ---------------------------------------------------------------------------------------------------------
# part, weight, channels (g = Google, a = AI assistants), plain label, idea when it fails (nl, en)

CHECKS = {
    "title": ("pages", 3, "ga", ("Elke pagina heeft een duidelijke titel", "Every page has a clear title"),
              ("Geef elke pagina een eigen titel van 30-60 tekens die zegt waarover ze gaat.",
               "Give every page its own 30-60 character title that says what it is about.")),
    "title_unique": ("pages", 2, "g", ("Geen twee pagina's met dezelfde titel", "No two pages share a title"),
                     ("Maak elke paginatitel uniek.", "Make every page title unique.")),
    "description": ("pages", 3, "ga", ("Elke pagina heeft een korte samenvatting voor Google",
                                       "Every page has a short summary for Google"),
                    ("Schrijf per pagina één zin (70-155 tekens) met de belangrijkste feiten.",
                     "Write one sentence (70-155 characters) per page with the key facts.")),
    "h1": ("pages", 2, "ga", ("Eén hoofdkop per pagina", "One main heading per page"),
           ("Zet bovenaan elke pagina precies één hoofdkop die het onderwerp noemt.",
            "Put exactly one main heading naming the topic at the top of each page.")),
    "lang": ("pages", 1, "ga", ("De taal van elke pagina is aangegeven", "Each page declares its language"),
             ("Zet de taal van de pagina in de code (lang).", "Declare the page language (lang).")),
    "canonical": ("pages", 1, "g", ("Elke pagina wijst naar haar eigen vaste adres", "Each page names its own address"),
                  ("Voeg per pagina een canonical-link naar het eigen adres toe.",
                   "Add a canonical link to each page's own address.")),
    "share": ("pages", 1, "a", ("Mooi voorbeeld bij delen (titel + foto)", "Nice preview when shared (title + photo)"),
              ("Voeg een deelfoto en -titel toe (Open Graph).", "Add a share image and title (Open Graph).")),
    "alt": ("pages", 2, "ga", ("Foto's hebben een beschrijving", "Photos have a description"),
            ("Beschrijf elke foto in een korte zin (alt-tekst).", "Describe every photo in a short sentence (alt text).")),
    "status": ("access", 3, "ga", ("Alle pagina's openen zonder fout", "All pages open without errors"),
               ("Herstel pagina's die een fout geven.", "Fix pages that return an error.")),
    "https": ("access", 1, "ga", ("Beveiligde verbinding (https)", "Secure connection (https)"),
              ("Zet https aan.", "Switch on https.")),
    "indexable": ("access", 5, "ga", ("Google mag elke pagina opnemen", "Google may list every page"),
                  ("Haal 'noindex' weg van pagina's die gevonden moeten worden.",
                   "Remove 'noindex' from pages that should be found.")),
    "robots": ("access", 4, "ga", ("Google én AI-assistenten mogen de site lezen", "Google and AI assistants may read the site"),
               ("Laat Googlebot, GPTBot, ClaudeBot en PerplexityBot toe in robots.txt.",
                "Allow Googlebot, GPTBot, ClaudeBot and PerplexityBot in robots.txt.")),
    "ai_fetch": ("access", 3, "a", ("AI-assistenten krijgen de pagina echt te zien", "AI assistants actually get the page"),
                 ("Zorg dat de hosting AI-bots niet blokkeert (bv. Cloudflare 'Block AI bots').",
                  "Make sure hosting does not block AI bots (e.g. Cloudflare 'Block AI bots').")),
    "sitemap": ("access", 2, "g", ("Een inhoudstafel (sitemap) voor zoekmachines", "A table of contents (sitemap) for search engines"),
                ("Publiceer een sitemap.xml met alle pagina's.", "Publish a sitemap.xml listing every page.")),
    "server_text": ("access", 3, "ga", ("Tekst leesbaar zonder JavaScript", "Text readable without JavaScript"),
                    ("Zet de tekst rechtstreeks in de pagina, niet pas na laden via JavaScript.",
                     "Put the text in the page itself, not loaded later by JavaScript.")),
    "schema": ("facts", 4, "ga", ("Wie je bent staat beschreven in de code", "Who you are is described in the code"),
               ("Beschrijf op de homepage in gestructureerde gegevens wie je bent (schema.org, het type dat bij je past).",
                "Describe who you are in structured data on the homepage (schema.org, the type that fits you).")),
    "schema_fields": ("facts", 3, "ga", ("Adres, telefoon, uren, kaart en foto zitten erin", "Address, phone, hours, map and photo included"),
                      ("Vul die gegevens aan waar ze bestaan: adres, ligging op de kaart, foto, openingsuren en profielen.",
                       "Complete that data where it exists: address, map location, photo, opening hours and profiles.")),
    "schema_valid": ("facts", 2, "ga", ("De gegevens bevatten geen fouten", "The data has no errors"),
                     ("Herstel de gestructureerde gegevens die niet ingelezen kunnen worden.",
                      "Fix structured data that cannot be read.")),
    "nap": ("facts", 3, "ga", ("Telefoon en adres op elke pagina, overal hetzelfde", "Phone and address on every page, the same everywhere"),
            ("Toon telefoon en adres in de voettekst van elke pagina, overal in dezelfde vorm.",
             "Show phone and address in every page footer, in the same form everywhere.")),
    "contact_links": ("facts", 1, "g", ("Bellen of mailen met één tik", "Call or mail with one tap"),
                      ("Maak telefoon en e-mail klikbaar (tel:/mailto:).", "Make phone and e-mail clickable (tel:/mailto:).")),
    "faq": ("answers", 3, "a", ("Antwoorden op veelgestelde vragen", "Answers to frequently asked questions"),
            ("Zet de vragen die mensen echt stellen met hun antwoord op een pagina.",
             "Put the questions people really ask, with their answers, on a page.")),
    "faq_schema": ("answers", 1, "ga", ("Die vragen zijn ook voor machines gemarkeerd", "Those questions are marked up for machines"),
                   ("Markeer de bestaande vragenlijst als FAQPage.", "Mark the existing question list up as FAQPage.")),
    "depth": ("answers", 2, "a", ("Genoeg uitleg per pagina", "Enough explanation per page"),
              ("Leg per onderwerp in gewone woorden uit wat, voor wie, hoe en wat het kost.",
               "Explain each topic in plain words: what, for whom, how and what it costs.")),
    "headings": ("answers", 2, "ga", ("Tussenkoppen die zeggen wat volgt", "Subheadings that say what follows"),
                 ("Deel lange pagina's op met tussenkoppen die het onderwerp noemen.",
                  "Break long pages up with subheadings that name the topic.")),
    "place": ("answers", 2, "ga", ("De gemeente staat in titel of eerste zin", "The town appears in the title or first lines"),
              ("Noem de gemeente in de titel en de eerste zin van de homepage.",
               "Name the town in the homepage title and first sentence.")),
    "offer_facts": ("answers", 4, "ga", ("Datum, plaats, leeftijd en prijs staan leesbaar op elke aanbodpagina",
                                         "Date, place, age and price are readable on every offer page"),
                    ("Zet op elke aanbodpagina datum, gemeente, leeftijd en prijs in gewone tekst, niet alleen in een "
                     "inschrijfknop of los geladen venster.", "Put date, town, age and price in plain text on every "
                     "offer page, not only inside a booking button or a widget loaded later.")),
    "offers": ("facts", 1, "ga", ("Elk aanbod staat ook met zijn feiten in de code",
                                  "Every offer also has its facts in the code"),
               ("Beschrijf elk aanbod in gestructureerde gegevens met datum, plaats, leeftijd en prijs.",
                "Describe every offer in structured data with its date, place, age and price.")),
    "offers_current": ("access", 3, "ga", ("Geen voorbij aanbod dat zich als actueel voordoet",
                                           "No past offers presented as current"),
                       ("Haal voorbije data uit de sitemap en verwijs hun pagina's door naar de volgende editie of "
                        "het overzicht.", "Take past dates out of the sitemap and send their pages on to the next "
                        "edition or the overview.")),
    "offer_place": ("pages", 2, "ga", ("De gemeente staat in de titel van elke aanbodpagina",
                                       "The town is in the title of every offer page"),
                    ("Noem de gemeente in de titel van elke aanbod- en locatiepagina.",
                     "Name the town in the title of every offer and location page.")),
    "place_pages": ("answers", 3, "ga", ("Elke plaats met aanbod heeft een eigen pagina met dat aanbod",
                                        "Every place with offers has its own page listing them"),
                    ("Maak per gemeente of locatie een pagina met wat er daar te doen is: mensen zoeken dicht bij huis.",
                     "Make a page per town or location with what is on there: people search close to home.")),
    "profiles": ("facts", 1, "ga", ("Sociale profielen zijn aan de site gekoppeld", "Social profiles are linked to the site"),
                 ("Koppel in de code je sociale profielen en het Google-bedrijfsprofiel van je zetel aan de site.",
                  "Link your social profiles and the Google Business Profile of your main address to the site in the code.")),
    "hreflang": ("languages", 3, "ga", ("Google weet welke pagina bij welke taal hoort", "Google knows which page is which language"),
                 ("Koppel elke pagina aan haar vertaling (hreflang).", "Link each page to its translation (hreflang).")),
    "speed": ("speed", 3, "g", ("Snel op een gsm", "Fast on a phone"),
              ("Maak de site lichter: kleinere foto's, minder scripts.", "Make the site lighter: smaller photos, fewer scripts.")),
}
PARTS = {
    "pages": ("Elke pagina zegt duidelijk waarover ze gaat", "Every page says clearly what it is about"),
    "access": ("Google en AI-assistenten kunnen alles lezen", "Google and AI assistants can read everything"),
    "facts": ("Google en AI-assistenten herkennen je gegevens", "Google and AI assistants recognise your details"),
    "answers": ("Antwoorden op wat mensen vragen", "Answers to what people ask"),
    "languages": ("Taalversies aan elkaar gekoppeld", "Language versions linked to each other"),
    "speed": ("Snel op een gsm", "Fast on a phone"),
}


def frac(xs) -> float:
    xs = list(xs)
    return sum(1 for x in xs if x) / len(xs) if xs else 0.0


def has(o: dict, k: str) -> bool:
    return o.get(k) not in (None, "", [], {})


def when(v) -> datetime | None:
    """A schema date or datetime as an aware datetime (a bare date = end of that day); None when invalid."""
    try:
        d = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if len(str(v).strip()) <= 10:
        d = d.replace(hour=23, minute=59)
    return d if d.tzinfo else d.astimezone()


def is_offer(o: dict) -> bool:
    return any(t.endswith("Event") or t in {"Course", "Festival"} | PRICE_ONLY for t in types(o))


def offer_complete(o: dict) -> float:
    """Share of date, place and price an offer carries (price only for a product or service)."""
    inst = [x for x in (o.get("hasCourseInstance") if isinstance(o.get("hasCourseInstance"), list)
                        else [o.get("hasCourseInstance")]) if isinstance(x, dict)]
    offers = o.get("offers") if isinstance(o.get("offers"), list) else [o.get("offers")]
    price = any(isinstance(x, dict) and (has(x, "price") or has(x, "lowPrice")) for x in offers) or bool(
        o.get("isAccessibleForFree"))
    if types(o) & PRICE_ONLY:
        return float(price)
    date_ok = any(has(o, k) for k in ("startDate", "eventSchedule")) or any(
        has(x, "startDate") or has(x, "courseSchedule") for x in inst)
    place = has(o, "location") or any(has(x, "location") for x in inst)
    age = any(has(o, k) for k in ("typicalAgeRange", "audience", "suggestedMinAge"))
    return (date_ok + place + price + age) / 4


def slug(x: str) -> str:
    x = unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", x).strip("-")


def town_of(o: dict) -> str:
    return place_of(o)[0]


def place_of(o: dict) -> tuple[str, str]:
    """(town, the venue's own name) of an offer's location."""
    loc = o.get("location")
    for x in (loc if isinstance(loc, list) else [loc]):
        addr = x.get("address") if isinstance(x, dict) else None
        if isinstance(addr, dict) and addr.get("addressLocality"):
            return str(addr["addressLocality"]), str(x.get("name") or "")
    return "", ""


def online_checks(c: dict, ok: list[dict], biz: list[dict]) -> dict[str, tuple[float, str]]:
    pp = [p["page"] for p in ok]
    home = pp[0]
    res: dict[str, tuple[float, str]] = {}
    per_page = [[o for o in ld_objects(p)[0] if is_offer(o)] for p in pp]
    offers = [o for os_ in per_page for o in os_]
    full = sum(1 for o in offers if offer_complete(o) == 1)
    res["offers"] = (sum(map(offer_complete, offers)) / len(offers) if offers else 0.0,
                     f"{len(offers)} aanbod, {full} met datum, plaats en prijs" if offers else "geen aanbod in de code")
    towns = [(p, next((town_of(o) for o in os_ if town_of(o)), "")) for p, os_ in zip(pp, per_page)]
    towns = [(p, t) for p, t in towns if t]
    if towns:  # no offer names its town: nothing to check here, "offers" already says it
        hit = sum(1 for p, t in towns if t.lower() in p.title.lower())
        res["offer_place"] = (hit / len(towns), f"{hit}/{len(towns)}")
        # a landing page per town or per venue: a sitemap path segment that is the venue, or is or ends in the
        # town (/kampen/kortrijk, /zomer-2027-kortrijk), not an offer whose slug merely starts with it
        places = sorted({place_of(o) for os_ in per_page for o in os_ if place_of(o)[0]})
        one_town = len({t for t, _ in places}) == 1
        head = (home.title + " " + " ".join(home.headings[:1])).lower()

        host = urlparse(c["base"]).netloc
        offer_dirs = {urlparse(o["url"]).path.rstrip("/").rsplit("/", 1)[0] for o, os_ in zip(ok, per_page) if os_}

        def lists_offers(path: str) -> bool:
            """The landing page links to at least one page of the offer pages' own kind, on this site."""
            r = fetch(c["base"] + path)
            if r["status"] != 200:
                return False
            got = {urlparse(u) for u in (join(r["url"], h) for h in parse(r["body"]).links) if u}
            return any(q.netloc == host and q.path.rstrip("/").rsplit("/", 1)[0] in offer_dirs
                       and q.path.rstrip("/") not in offer_dirs | {path.rstrip("/")} for q in got)

        def landing(town: str, venue: str) -> bool:
            if one_town and re.search(rf"(?<!\w){re.escape(town.lower())}(?!\w)", head):
                return True
            cands = [pa for pa in c.get("paths", []) if any(
                seg == slug(town) or seg.endswith("-" + slug(town)) or venue and seg == slug(venue)
                for seg in pa.strip("/").split("/"))]
            return any(lists_offers(pa) for pa in cands[:2])
        with ThreadPoolExecutor(6) as ex:
            own = [pl for pl, hit in zip(places, ex.map(lambda pl: landing(*pl), places)) if hit]
        res["place_pages"] = (len(own) / len(places), f"{len(own)}/{len(places)} plaatsen: " +
                              ", ".join(v or t for t, v in places)[:80])
    # facts a parent (and a machine reading only the text) sees: the offer's own date, town, age and price
    months = "|".join(m.replace(" ", "|") for m in MONTHS_ALL.values())
    any_date = rf"\b\d{{1,2}}\s*[/.]\s*\d{{1,2}}\b|\b\d{{1,2}}\s+({months})\b"
    any_price = r"€\s?\d+|\b\d+([,.]\d+)?\s?(€|euro|eur)\b|\bgratis\b|\bfree\b"
    age_rx = (r"\b\d{1,2}\s*(-|–|tot|à|to)\s*\d{1,2}\s*(jaar|j\b|years|ans)|"
              r"\b(vanaf|from|dès)\s*\d{1,2}\s*(jaar|years|ans)|\b\d{1,2}\s*(jaar|years|ans)\b|"
              r"\b(geboren|geboortejaar|born|né)\D{0,12}(19|20)\d{2}|\b\d(ste|de|e)?\s*(-|–|tot)?\s*\d?(ste|de|e)?\s*"
              r"(leerjaar|kleuterklas|middelbaar)")

    def facts_seen(p: Page, o: dict) -> float:
        """Date, town, price and age as text: the offer's own values when its code names them, else any of that kind."""
        text = " ".join(p.words).lower()
        d = when(o.get("startDate")) if has(o, "startDate") else None
        if d:
            names = [m.split()[d.month - 1] for m in MONTHS_ALL.values()]
            date_ok = bool(re.search(rf"\b0?{d.day}\s*[/.-]\s*0?{d.month}\b", text) or any(
                re.search(rf"\b{d.day}\s+{n}\b", text) for n in names))
        else:
            date_ok = bool(re.search(any_date, text))
        offers = o.get("offers") if isinstance(o.get("offers"), list) else [o.get("offers")]
        price = next((str(x.get("price") or x.get("lowPrice")) for x in offers if isinstance(x, dict)
                      and (has(x, "price") or has(x, "lowPrice"))), "")
        whole = re.escape(price.split(".")[0].split(",")[0]) if price else ""
        price_ok = bool(re.search(rf"€\s?{whole}\b|\b{whole}([,.]\d+)?\s?(€|euro|eur)\b" if whole else any_price, text))
        hits = [date_ok, price_ok, bool(re.search(age_rx, text))]
        town = town_of(o)
        if town:  # no town known: three facts, not a free fourth
            hits.append(town.lower() in text)
        return sum(hits) / len(hits)
    seen = [facts_seen(p, os_[0]) for p, os_ in zip(pp, per_page) if os_]
    # a page whose offer loads in a widget of another site is an offer page whose facts are not its own text
    widget = [facts_seen(p, {}) for p, os_ in zip(pp, per_page) if not os_ and embedded(p)]
    if not seen:  # no offer in the code: the biggest group of pages outside the menu stands in for the offer pages
        menu = {urlparse(join(c["base"] + "/", h)).path.rstrip("/") for h in home.links}
        groups: dict[str, list[Page]] = {}
        for o, p in zip(ok[1:], pp[1:]):
            path = urlparse(o["url"]).path.rstrip("/")
            if path not in menu:
                groups.setdefault(path.rsplit("/", 1)[0], []).append(p)
        if max(map(len, groups.values()), default=0) < 2:  # the home page links its offers too: group them all
            groups = {}
            for o, p in zip(ok[1:], pp[1:]):
                path = urlparse(o["url"]).path.rstrip("/")
                if path.count("/") >= 2:  # /kampen/x, not top-level pages like /contact
                    groups.setdefault(path.rsplit("/", 1)[0], []).append(p)
        biggest = [p for p in max(groups.values(), key=len, default=[]) if not embedded(p)]
        seen = [facts_seen(p, {}) for p in biggest] if len(biggest) >= 2 else []
    in_widget = not seen and bool(widget)  # a booking page with the widget is no offer page when offers have their own
    seen = seen or widget
    if seen:
        res["offer_facts"] = (sum(seen) / len(seen), f"{len(seen)} aanbodpagina's"
                              + (" in een venster van een andere site" if in_widget else ""))
    def last_day(o: dict) -> datetime | None:
        inst = o.get("hasCourseInstance") if isinstance(o.get("hasCourseInstance"), list) else [o.get("hasCourseInstance")]
        ds = [when(x.get("endDate") or x.get("startDate")) for x in [o, *inst] if isinstance(x, dict)
              and (has(x, "endDate") or has(x, "startDate"))]
        ds = [d for d in ds if d]
        return max(ds) if ds else None
    dated = [d for d in map(last_day, offers) if d]
    if dated:
        now = datetime.now().astimezone()
        past = sum(1 for d in dated if d < now)
        res["offers_current"] = (1 - past / len(dated), f"{past}/{len(dated)} voorbij")
    same_as = [x for o in biz for x in (o.get("sameAs") if isinstance(o.get("sameAs"), list) else [o.get("sameAs")])
               if isinstance(x, str) and x.startswith("http")]
    res["profiles"] = (1.0 if same_as else 0.0, "")
    return res


def score_site(c: dict, assume_indexable: bool = False, city: str = "", speed: dict | None = None,
               profile: str = "local") -> dict:
    ok = [p for p in c["pages"] if p["status"] == 200]
    pp = [p["page"] for p in ok]
    home = pp[0] if pp else Page()
    res: dict[str, tuple[float, str]] = {}
    titles = [p.title for p in pp]
    res["title"] = (frac(15 <= len(t) <= 65 for t in titles), f"{len(titles)} pagina's")
    # unique within a language: a translated twin may share its title ("Contact · Naam")
    keyed = [(p.lang[:2], p.title) for p in pp]
    res["title_unique"] = (len(set(keyed)) / len(keyed) if keyed else 0, f"{len(set(keyed))}/{len(keyed)} uniek")
    descs = [p.meta.get("description", "").strip() for p in pp]
    per = [1.0 if 50 <= len(x) <= 170 else 0.5 if x else 0.0 for x in descs]
    uniq = len(set((p.lang[:2], x) for p, x in zip(pp, descs) if x)) / len(descs) if descs else 0
    res["description"] = (sum(per) / len(per) * uniq if per else 0.0, f"{len(set(descs))}/{len(descs)} verschillend")
    res["h1"] = (frac(p.h1 == 1 for p in pp), "")
    res["lang"] = (frac(bool(p.lang) for p in pp), "")
    res["canonical"] = (frac(p.canonical and urlparse(urljoin(o["url"], p.canonical)).path.rstrip("/") ==
                             urlparse(o["url"]).path.rstrip("/") for o, p in zip(ok, pp)), "")
    res["share"] = (frac(p.meta.get("og:title") and p.meta.get("og:image") for p in pp), "")
    imgs = [i for p in pp for i in p.imgs]
    res["alt"] = (frac("alt" in i for i in imgs) if imgs else 1.0, f"{len(imgs)} foto's")
    res["status"] = (len(ok) / len(c["pages"]) if c["pages"] else 0, f"{len(ok)}/{len(c['pages'])}")
    res["https"] = (1.0 if c["base"].startswith("https://") else 0.0, "")
    def blocks(v: str) -> bool:
        return bool(re.search(r"\b(noindex|none)\b", v.lower()))
    noindex = [blocks(p["page"].meta.get("robots", "")) or blocks(p["page"].meta.get("googlebot", ""))
               or blocks(p["x_robots"]) for p in ok]
    res["indexable"] = (1.0, "voorbeeldsite: wordt aangezet bij livegang") if assume_indexable else (
        1 - frac(noindex) if ok else 0.0, f"{sum(noindex)} pagina's met noindex")
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(c["robots"].splitlines())
    paths = [urlparse(p["url"]).path or "/" for p in ok][:10]
    allowed = {a: frac(rp.can_fetch(a, c["base"] + pth) for pth in paths) for a in ROBOTS_AGENTS}
    blocked = [a for a, v in allowed.items() if v < 1]
    if assume_indexable and all(v == 0 for v in allowed.values()):
        res["robots"] = (1.0, "voorbeeldsite: robots.txt gaat open bij livegang")
    else:
        res["robots"] = (sum(allowed.values()) / len(allowed), "geblokkeerd: " + ", ".join(blocked) if blocked else "")
    res["ai_fetch"] = (frac(s == 200 for s in c["bots"].values()), ", ".join(f"{k} {v}" for k, v in c["bots"].items()))
    res["sitemap"] = (1.0 if c["sitemap_ok"] else 0.0, "")
    res["server_text"] = (frac(len(p.words) >= 80 for p in pp), "")
    objs, bad = [], 0
    for p in pp:
        o, b = ld_objects(p)
        objs += o
        bad += b
    biz = [o for o in ld_objects(home)[0] if types(o) & BUSINESS_TYPES]
    res["schema"] = (1.0 if biz else 0.0, ", ".join(sorted(types(biz[0]))) if biz else "")
    fields = set().union(*(o.keys() for o in biz)) if biz else set()
    if "openingHours" in fields:
        fields.add("openingHoursSpecification")
    if "hasMap" in fields:
        fields.add("geo")
    res["schema_fields"] = (len(fields & set(BUSINESS_FIELDS)) / len(BUSINESS_FIELDS),
                            "ontbreekt: " + ", ".join(f for f in BUSINESS_FIELDS if f not in fields) if biz else "")
    n_ld = sum(len(p.ld) for p in pp)
    res["schema_valid"] = ((n_ld - bad) / n_ld if n_ld else 0.0, f"{n_ld} blokken, {bad} fout")
    phone = next((str(o.get("telephone")) for o in biz if o.get("telephone")), "") or next(
        (lnk[4:] for p in pp for lnk in p.links if lnk.startswith("tel:")), "")
    if not phone:  # no schema, no tel: link: the most frequent phone-like number in the site's text
        found = re.findall(r"(?:\+\d{2}[\s.]?|\b0)\d{1,3}(?:[\s./-]?\d{2,3}){3}\b", " ".join(t for p in pp for t in p.text))
        phone = max(set(found), key=found.count) if found else ""
    digits = re.sub(r"\D", "", phone)[-8:]
    res["nap"] = (frac(digits and digits in re.sub(r"\D", "", " ".join(p.text)) for p in pp) if digits else 0.0,
                  f"telefoon …{digits}" if digits else "geen telefoonnummer gevonden")
    res["contact_links"] = ((any(lnk.startswith("tel:") for lnk in home.links) +
                             any(lnk.startswith("mailto:") for p in pp for lnk in p.links)) / 2, "")
    has_faq = any(p.summaries >= 3 or p.accordions >= 3 or sum(h.endswith("?") for h in p.headings) >= 3 for p in pp)
    res["faq"] = (1.0 if has_faq else 0.0, "")
    res["faq_schema"] = (1.0 if any("FAQPage" in types(o) for o in objs) else 0.0, "")
    res["depth"] = (frac(len(p.words) >= 200 for p in pp), f"gem. {sum(len(p.words) for p in pp) // max(len(pp), 1)} woorden")
    res["headings"] = (frac(len(p.headings) - p.h1 >= 2 for p in pp), "")
    city = city or next((str(o.get("address", {}).get("addressLocality", "")) for o in biz
                         if isinstance(o.get("address"), dict)), "")
    first = (home.title + " " + " ".join(home.headings[:1]) + " " + " ".join(home.words[:120])).lower()
    res["place"] = (1.0 if city and city.lower() in first else 0.0, city)
    multi = any(len(p.hreflang) >= 2 for p in pp) or len({p.lang[:2] for p in pp if p.lang}) > 1 or any(
        re.match(r"/en(/|$)", urlparse(p["url"]).path) for p in ok)  # not /endodontie/
    if multi:
        linked = sum(1 for p in pp if len(p.hreflang) >= 2)
        res["hreflang"] = (linked / len(pp) if pp else 0.0, f"{linked}/{len(pp)}")
    if profile == "online" and pp:
        res.update(online_checks(c, ok, biz))
    if speed:
        res["speed"] = (speed["score"], speed["detail"])
    return {"url": c["base"], "pages": len(c["pages"]), "checks": {k: {"score": round(v[0], 3), "detail": v[1]}
                                                                    for k, v in res.items()},
            "speed": speed, "assume_indexable": assume_indexable, "date": date.today().isoformat()}


def totals(s: dict) -> dict:
    def avg(keys):
        ws = [(CHECKS[k][1], s["checks"][k]["score"]) for k in keys]
        return round(100 * sum(w * v for w, v in ws) / sum(w for w, _ in ws)) if ws else None
    keys = list(s["checks"])
    parts = {pt: avg([k for k in keys if CHECKS[k][0] == pt]) for pt in PARTS}
    google, ai = avg([k for k in keys if "g" in CHECKS[k][2]]), avg([k for k in keys if "a" in CHECKS[k][2]])
    # headline = the mean of the two channels a reader sees next to it, never outside their range
    return {"overall": round((google + ai) / 2), "google": google, "ai": ai,
            "parts": {k: v for k, v in parts.items() if v is not None}}


def lighthouse(url: str, runs: int) -> dict | None:
    """Median mobile Lighthouse performance over `runs` runs (local Chrome, simulated 4G throttling)."""
    got = []
    for _ in range(runs):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "lh.json"
            cmd = ["pnpm", "dlx", "lighthouse@12.8.2", url, "--quiet", "--only-categories=performance",
                   "--output=json", f"--output-path={out}", "--chrome-flags=--headless=new --no-sandbox"]
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
                lh = json.loads(out.read_text())
                got.append((float(lh["categories"]["performance"]["score"]),
                            lh["audits"]["largest-contentful-paint"]["numericValue"] / 1000,
                            lh["audits"]["total-byte-weight"]["numericValue"] / 1e6))
            except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError) as exc:
                sys.stderr.write(f"lighthouse failed for {url}: {exc} {locals().get('r') and r.stderr[-200:]}\n")
                return None
    got.sort()
    perf, lcp, mb = got[len(got) // 2]
    return {"score": perf, "lcp_s": round(lcp, 1), "mb": round(mb, 2), "source": "lighthouse",
            "detail": f"Lighthouse mobiel {round(perf * 100)}, grootste beeld na {lcp:.1f}s, {mb:.1f} MB"}


def weight_speed(c: dict) -> dict:
    """Fallback without Chrome: homepage weight (HTML + images/CSS/JS it references) and server response time."""
    home = c["pages"][0]
    if home["status"] != 200:  # an unreachable homepage is not a fast one
        return {"score": 0.0, "mb": None, "ttfb_s": None, "source": "weight", "detail": "homepage niet bereikbaar"}
    p = home["page"]
    refs = [urljoin(home["url"], i.get("src", "")) for i in p.imgs if i.get("src") and not i["src"].startswith("data:")]
    refs += re.findall(r'(?:href|src)=["\']([^"\']+\.(?:css|js)(?:\?[^"\']*)?)', c["home"]["body"])
    refs = [urljoin(home["url"], r) for r in refs][:40]
    with ThreadPoolExecutor(8) as ex:
        sizes = list(ex.map(lambda u: fetch(u)["bytes"], refs))
    mb = (home["bytes"] + sum(sizes)) / 1e6
    score = max(0.0, min(1.0, 1 - (mb - 1) / 4)) * 0.7 + max(0.0, min(1.0, 1 - (home["ttfb"] - 0.2) / 1.3)) * 0.3
    return {"score": round(score, 2), "mb": round(mb, 2), "ttfb_s": round(home["ttfb"], 2), "source": "weight",
            "detail": f"{mb:.1f} MB, server antwoordt na {home['ttfb']:.2f}s"}


def copied_share(old: dict, new: dict, n: int = 8) -> float:
    """Share of the new site's 8-word sequences (in text runs of 12+ words: no menus or buttons) found word for word
    on the old site. Only the sampled pages count, so it errs low."""
    def runs(c):
        return [r.split() for p in c["pages"] if p["status"] == 200 for r in p["page"].text if len(r.split()) >= 12]

    def grams(w):
        return {" ".join(w[j:j + n]).lower() for j in range(len(w) - n + 1)}
    seen = set().union(*(grams(w) for w in runs(old))) if runs(old) else set()
    mine = set().union(*(grams(w) for w in runs(new))) if runs(new) else set()
    return round(len(mine & seen) / len(mine), 2) if mine else 0.0


# Booking or offer widgets another site loads into the page (script that builds an iframe, or the iframe itself).
# Google may credit their text to the page only when it runs the script; AI assistants' crawlers do not run it.
EMBED_HINTS = ("inschrijven.kampadmin.be",)
EMBED_SLOTS = {"kampadmin-booking"}  # the element a site-wide widget script fills with the offer
NOT_CONTENT = ("youtube", "vimeo", "google.com/maps", "maps.google", "googletagmanager", "recaptcha", "newsletter")


def embedded(pg: Page) -> bool:
    """The page's offer loads in later from another site (a widget slot, or an iframe of a booking host)."""
    return any(f.startswith("#") or any(h in f for h in EMBED_HINTS) and not any(x in f for x in NOT_CONTENT)
               for f in pg.frames)


def embeds(c: dict) -> int:
    return sum(1 for pg in c["pages"] if pg["status"] == 200 and embedded(pg["page"]))


LINKS_MAX = 150  # internal links of the current site checked for a dead end, 3 at a time: hosts ban faster



def dead_links(old: dict, new_base: str) -> dict:
    """Links on the current site's sampled pages that end on an error page, and whether the same address works on
    the new site (its redirects included). A trust section of the report, never part of the score."""
    host = urlparse(old["base"]).netloc
    found: dict[str, str] = {}  # link -> first page it was seen on
    for pg in old["pages"]:
        if pg["status"] != 200:
            continue
        for h in pg["page"].links:
            u = urljoin(pg["url"], h).split("#")[0]
            if urlparse(u).netloc == host and urlparse(u).scheme in ("http", "https") and not re.search(
                    r"\.(pdf|jpe?g|png|zip|xml)$", u, re.I):
                found.setdefault(u, urlparse(pg["url"]).path or "/")
    links = sorted(found)[:LINKS_MAX]

    def status(u: str) -> int:
        st = fetch(u, method="HEAD")["status"]
        return fetch(u)["status"] if st in (0, 403, 405) else st  # some hosts refuse HEAD
    with ThreadPoolExecutor(3) as ex:  # 8 at a time got our IP blocked by a customer's host (2026-12)
        sts = dict(zip(links, ex.map(status, links)))
    broken = [u for u in links if sts[u] in (404, 410)]  # a 429 or 5xx is a busy host, not a missing page

    def on_new(u: str) -> int:
        q = urlparse(u)
        r = fetch(new_base.rstrip("/") + (q.path or "/") + (f"?{q.query}" if q.query else ""))
        soft404 = re.search(r"\b404\b|niet gevonden|not found|bestaat niet", parse(r["body"]).title.lower())
        return 404 if r["status"] == 200 and soft404 else r["status"]
    with ThreadPoolExecutor(3) as ex:
        new_sts = list(ex.map(on_new, broken))
    return {"checked": len(links), "broken": [{"path": urlparse(u).path or "/", "on": found[u], "status": sts[u],
                                                "new_status": n} for u, n in zip(broken, new_sts)]}


def run_score(url: str, assume_indexable: bool, use_lh: bool, runs: int, city: str,
              sample: list[str] | None = None, profile: str = "local") -> dict:
    return finish(crawl(url, sample), assume_indexable, use_lh, runs, city, profile)


def finish(c: dict, assume_indexable: bool, use_lh: bool, runs: int, city: str, profile: str = "local") -> dict:
    speed = (lighthouse(c["base"] + "/", runs) if use_lh else None) or weight_speed(c)
    s = score_site(c, assume_indexable, city, speed, profile)
    na = set(ONLINE_NA if profile == "online" else ()) | ({"place"} if not s["checks"]["place"]["detail"] else set())
    s["checks"] = {k: v for k, v in s["checks"].items() if k not in na}  # not scored and never suggested
    s["profile"], s["na"] = profile, sorted(na)
    s["totals"] = totals(s)
    return s


# --- report ---------------------------------------------------------------------------------------------------------

MONTHS = {"nl": ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober",
                 "november", "december"],
          "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                 "November", "December"]}

T = {
    "nl": {"title": "Je nieuwe website is klaar om veel beter gevonden te worden",
           "title_up": "Je nieuwe website wordt beter gevonden", "title_flat": "Hoe goed word je gevonden?",
           "sub": "In Google én in AI-assistenten zoals ChatGPT, Perplexity en Google AI.",
           "old": "Huidige website", "new": "Nieuwe website", "now": "nu", "new_short": "nieuw", "live": "bij livegang",
           "google": "Google", "ai": "AI-assistenten", "overall": "Vindbaarheidsscore", "speed": "Laadtijd op gsm",
           "faster": "{x}× sneller", "where": "Waar het verschil zit", "ok": "Al in orde",
           "today": "Vandaag, met je huidige website", "measured": "Gemeten op {date}.", "term": "Zoekterm",
           "web": "Google", "maps": "Google Maps", "out": "> 20", "out_legend": "> 20 = niet bij de eerste 20 resultaten",
           "ai_today": "Wat AI-assistenten vandaag antwoorden", "mentioned": "noemt je", "not_mentioned": "noemt je niet",
           "ai_sum": "Genoemd in {n} van de {m} antwoorden.", "ideas": "Dit kan je nog verbeteren",
           "how": "Hoe we meten", "honest": "Eerlijke verwachting", "preview": "Voorbeeldversie",
           "method": "Score op 100 uit {n} automatische controles van wat Google en AI-assistenten op elke pagina lezen. "
                     "Geen inschatting: dezelfde site geeft dezelfde score.",
           "promise": "Een hogere score maakt goed gevonden worden waarschijnlijker; een plaats in Google of een "
                      "vermelding in een AI-antwoord kan niemand beloven. Wat andere sites over je schrijven (gemeente, "
                      "verenigingen, pers) telt daarbij zwaar mee en meten we hier niet.",
           "prelaunch": "De nieuwe website houdt zoekmachines nog bewust buiten. Die ene instelling gaat aan bij de "
                        "verhuis naar je eigen domein; de score toont de site vanaf dat moment.",
           "lang_note": "{k} van de {n} pagina's zijn al aan hun vertaling gekoppeld.",
           "all_ok": "Alle {n} controles zijn in orde. Wat nu nog helpt, is inhoud:",
           "embed": "Je aanbod wordt je eigen tekst",
           "embed_body": "Op je huidige website laadt het aanbod in een venster van je inschrijvingssysteem: handig, want zo "
                         "blijft alles altijd juist. Maar Google leest dat alleen als het de pagina volledig opbouwt, en "
                         "AI-assistenten zien daar een lege plek. Op de nieuwe website staat elk aanbod als gewone "
                         "tekst op je eigen pagina's.",
           "dead": "Dode links opgevangen",
           "dead_body": "Op je huidige website leiden {n} links naar een pagina die niet meer bestaat: bezoekers en "
                        "Google krijgen daar een foutpagina. Op de nieuwe website leiden {k} daarvan naar een pagina "
                        "die wel bestaat.",
           "dead_list": "Welke links", "dead_on": "op", "dead_ok": "werkt", "dead_no": "nog niet"},
    "en": {"title": "Your new website is ready to be found much better",
           "title_up": "Your new website will be found better", "title_flat": "How well will you be found?",
           "sub": "In Google and in AI assistants such as ChatGPT, Perplexity and Google AI.",
           "old": "Current website", "new": "New website", "now": "now", "new_short": "new", "live": "at go-live",
           "google": "Google", "ai": "AI assistants", "overall": "Findability score", "speed": "Load time on a phone",
           "faster": "{x}× faster", "where": "Where the difference is", "ok": "Already fine",
           "today": "Today, with your current website", "measured": "Measured on {date}.", "term": "Search term",
           "web": "Google", "maps": "Google Maps", "out": "> 20", "out_legend": "> 20 = not in the first 20 results",
           "ai_today": "What AI assistants answer today", "mentioned": "mentions you",
           "not_mentioned": "does not mention you", "ai_sum": "Mentioned in {n} of {m} answers.",
           "ideas": "What you can still improve", "how": "How we measure", "honest": "Honest expectation",
           "preview": "Preview version",
           "method": "Score out of 100 from {n} automatic checks of what Google and AI assistants read on every page. "
                     "No guesswork: the same site gives the same score.",
           "promise": "A higher score makes being found more likely; nobody can promise a Google position or a "
                      "mention in an AI answer. What other sites write about you (your town, clubs, press) weighs "
                      "heavily there and is not measured here.",
           "prelaunch": "The new website still keeps search engines out on purpose. That one setting is switched on "
                        "when it moves to your own domain; the score shows the site from that moment.",
           "lang_note": "{k} of {n} pages are already linked to their translation.",
           "all_ok": "All {n} checks pass. What still helps now is content:",
           "embed": "Your offers become your own text",
           "embed_body": "On your current website the offers load in a window of your booking system: handy, as it is "
                         "always up to date. But Google only reads that when it builds the page in full, and AI assistants "
                         "see an empty space there. On the new website every offer is plain text on your own pages.",
           "dead": "Dead links caught",
           "dead_body": "On your current website {n} links lead to a page that no longer exists: visitors and Google "
                        "get an error page there. On the new website {k} of them lead to a page that does exist.",
           "dead_list": "Which links", "dead_on": "on", "dead_ok": "works", "dead_no": "not yet"},
}
L = {"nl": 0, "en": 1}
# One plain sentence per part (the part titles live in PARTS).
PART_WHY = {
    "pages": ("Elke pagina heeft een eigen titel en een korte samenvatting die Google in de zoekresultaten toont.",
              "Every page has its own title and a short summary that Google shows in its results."),
    "access": ("Google en AI-assistenten mogen elke pagina lezen en krijgen de tekst meteen te zien.",
               "Google and AI assistants may read every page and get the text straight away."),
    "facts": ("Naam, adres, telefoon en ligging staan zo in de code dat machines ze zeker juist overnemen.",
              "Name, address, phone and location are in the code so machines copy them correctly."),
    "answers": ("De vragen die mensen stellen staan met hun antwoord op de site, met duidelijke tussenkoppen.",
                "The questions people ask are answered on the site, under clear headings."),
    "languages": ("Google weet welke Engelse pagina bij welke Nederlandse hoort.",
                  "Google knows which English page belongs to which Dutch one."),
}

# An organisation with offers in many places: its facts are who it is and what it offers, not one address.
PART_WHY_ONLINE = {
    "facts": ("Wie je bent en wat je aanbiedt, staat zo in de code dat machines het zeker juist overnemen.",
              "Who you are and what you offer is in the code so machines copy it correctly."),
}

CSS = """
:root{color-scheme:light;--ink:#14212b;--muted:#4f5d6a;--line:#e3e8ed;--old:#9aa7b2;--new:#0f7b5f;--new-soft:#e3f4ee;
--warn:#b42318;--warn-soft:#fdecea;--card:#f6f8fa;--amber:#8a5500;--amber-soft:#fff4e0}
*{box-sizing:border-box}html{background:#fff}body{margin:0;background:#fff;color:var(--ink);
font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,Helvetica,Arial,sans-serif}
main{max-width:920px;margin:0 auto;padding:40px 24px 56px}
.eyebrow{font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:0 0 6px}
h1{font-size:34px;line-height:1.15;margin:0 0 8px;letter-spacing:-.01em}h2{font-size:21px;margin:44px 0 6px}
.sub{color:var(--muted);margin:0 0 24px;font-size:17px}.cap{color:var(--muted);font-size:14px;margin:0 0 12px}
.channels{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.ch{border:1px solid var(--line);border-radius:18px;padding:20px 22px}
.ch .k{font-weight:700;font-size:17px}
.ch .nums{display:flex;align-items:baseline;gap:10px;margin:6px 0 12px;flex-wrap:wrap}
.ch .o{font-size:26px;font-weight:700;color:var(--old)}.ch .n{font-size:52px;line-height:1;font-weight:800;color:var(--new)}
.ch .of{color:var(--muted);font-size:15px}.ch .ar{color:var(--new);font-size:24px;font-weight:700}
.pair{display:grid;grid-template-columns:auto 1fr;gap:4px 10px;align-items:center;font-size:13px;color:var(--muted)}
.bar{position:relative;height:10px;border-radius:6px;background:#eef1f4}
.bar i{position:absolute;left:0;top:0;bottom:0;border-radius:6px}.bar.o i{background:var(--old)}.bar.n i{background:var(--new)}
.strip{display:flex;flex-wrap:wrap;gap:10px 22px;align-items:center;background:var(--card);border-radius:14px;
padding:12px 18px;margin-top:12px;font-size:15px}
.strip b{font-size:17px}.strip .old{color:var(--muted);font-weight:600}
.pill{display:inline-block;text-align:center;border-radius:999px;padding:2px 10px;font-weight:700;font-size:14px;white-space:nowrap}
.top3{background:var(--new-soft);color:var(--new)}.mid{background:var(--amber-soft);color:var(--amber)}
.no{background:#f1f3f5;color:var(--muted)}.bad{background:var(--warn-soft);color:var(--warn)}
.part{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:18px;align-items:center;padding:14px 0;
border-top:1px solid var(--line)}
.part:first-child{border-top:0}.part .name{font-weight:650;font-size:17px}.part .why{font-size:14px;color:var(--muted)}
.part .note2{font-size:13px;color:var(--amber);margin-top:3px}
.bars{display:grid;grid-template-columns:auto 1fr 30px;gap:4px 8px;align-items:center;font-size:13px;color:var(--muted)}
.bars .num{text-align:right;font-variant-numeric:tabular-nums;color:var(--ink);font-weight:600}
.gain{grid-column:1/-1;justify-self:end}
table{width:100%;border-collapse:collapse;font-size:15px}th,td{text-align:left;padding:9px 8px;border-top:1px solid var(--line)}
th{font-size:13px;color:var(--muted);font-weight:600;border-top:0}td.r,th.r{text-align:right}
.scroll{overflow-x:auto}.legend{font-size:13px;color:var(--muted);margin:8px 0 0}
.lang{font-size:11px;font-weight:700;color:var(--muted);border:1px solid var(--line);border-radius:4px;padding:0 4px;margin-left:4px}
.ai{display:grid;gap:8px}.ai>div{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:11px 14px;
background:var(--card);border-radius:12px;font-size:15px}
.engines{display:flex;gap:8px;flex-wrap:wrap;justify-content:flex-end}
.ideas{counter-reset:i;list-style:none;padding:0;margin:10px 0 0;display:grid;gap:10px}
.ideas li{counter-increment:i;background:var(--card);border-radius:14px;padding:14px 16px 14px 56px;position:relative}
.ideas li:before{content:counter(i);position:absolute;left:16px;top:13px;width:28px;height:28px;border-radius:50%;
background:var(--new);color:#fff;font-weight:700;display:grid;place-items:center;font-size:15px}
.ideas b{display:block}.ideas span{font-size:14px;color:var(--muted)}
.notes{margin-top:44px;border-top:1px solid var(--line);padding-top:14px;display:grid;gap:6px;font-size:14px;color:var(--muted)}
.callout{background:#fffbeb;border:1px solid #fcd34d;border-radius:10px;padding:10px 14px;font-size:14px;margin:0 0 18px}
.minis{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
.mini{background:var(--card);border-radius:14px;padding:14px 16px}.mini .k{font-size:13px;color:var(--muted)}
.mini .v{font-size:24px;font-weight:800;color:var(--new)}.mini .s{font-size:13px;color:var(--muted)}
.charts{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:14px}
.chart{border:1px solid var(--line);border-radius:14px;padding:12px 14px}.chart .k{font-weight:700;font-size:15px}
.chart svg{display:block;width:100%;height:auto}
@media (max-width:640px){main{padding:28px 16px 44px}h1{font-size:26px}.channels,.charts{grid-template-columns:1fr 1fr;gap:10px}
.ch{padding:14px}.ch .n{font-size:38px}.ch .o{font-size:20px}.part{grid-template-columns:1fr;gap:8px}
.ai>div{flex-direction:column;align-items:flex-start;gap:6px}.charts{grid-template-columns:1fr}.engines{justify-content:flex-start}
.minis{grid-template-columns:1fr}.mid-month{display:none}}
@media (max-width:380px){.channels,.charts{grid-template-columns:1fr}}
@media print{main{padding:0}}
"""


def num(x: float, lang: str) -> str:
    s = f"{x:.1f}"
    return s.replace(".", ",") if lang == "nl" else s


def long_date(iso: str, lang: str) -> str:
    y, m, d = (int(p) for p in iso.split("-"))
    return f"{d} {MONTHS[lang][m - 1]} {y}" if lang == "nl" else f"{MONTHS[lang][m - 1]} {d}, {y}"


# Next steps once the checks pass: content no crawl can judge, so the report always has somewhere to go.
# (check it belongs to or None, profiles, (title, why) nl, (title, why) en); skipped while that check is a miss.
GROWTH = [
    (None, {"local", "online"},
     ("Beantwoord onderaan je belangrijkste pagina's de vragen die mensen het vaakst stellen, in je eigen woorden.",
      "AI-assistenten halen graag een kort, duidelijk antwoord op een concrete vraag aan."),
     ("Answer the questions people ask most at the bottom of your key pages, in your own words.",
      "AI assistants like to quote a short, clear answer to a concrete question.")),
    ("depth", {"local", "online"},
     ("Geef elke belangrijke pagina een eigen inleiding: wat, voor wie, waar, wanneer en wat het kost.",
      "Eigen, concrete tekst is wat Google en AI-assistenten aanhalen; algemene tekst zegt hen weinig."),
     ("Give every key page its own introduction: what, for whom, where, when and what it costs.",
      "Your own concrete text is what Google and AI assistants quote; generic text tells them little.")),
    (None, {"online"},
     ("Zorg dat andere sites naar je aanbod verwijzen: je gemeente, lokale verenigingen, scholen, pers en de "
      "overzichtssites waar mensen zoeken.", "Wat anderen over je schrijven, weegt voor AI-assistenten het zwaarst; "
      "je eigen site kan dat niet alleen."),
     ("Get other sites to link to your offers: your town, local clubs, schools, press and the listing sites where "
      "people search.", "What others write about you weighs most for AI assistants; your own site cannot do that alone.")),
    (None, {"online"},
     ("Vraag tevreden klanten om een review op Google en toon er enkele op de site.",
      "Reviews wegen mee in Google Maps, en AI-assistenten noemen ze in hun antwoord."),
     ("Ask happy customers for a Google review and show a few on the site.",
      "Reviews count in Google Maps, and AI assistants mention them in their answers.")),
    ("profiles", {"local", "online"},
     ("Hou je Google-bedrijfsprofiel (je zetel en elke eigen vaste locatie, geen gehuurde zalen) en sociale profielen gelijk met de site.",
      "Overal dezelfde feiten maken het voor machines zeker dat het om jou gaat."),
     ("Keep your Google Business Profile (your main address and each permanent venue of your own, no rented halls) and social profiles in line with the site.",
      "The same facts everywhere make machines sure it is you.")),
    (None, {"online"},
     ("Bundel je aanbod per thema of werking op één pagina met een eigen uitleg: mensen zoeken ook op onderwerp.",
      "Zo'n pagina vangt zoekvragen op een onderwerp op, los van datum of plaats."),
     ("Gather your offers per theme or line on one page with its own explanation: people also search by topic.",
      "Such a page catches searches on a topic, whatever the date or place.")),
    (None, {"local", "online"},
     ("Werk de site bij zodra er iets verandert en zet nieuw aanbod of nieuws er meteen op.",
      "Actuele pagina's worden vaker opnieuw gelezen en getoond."),
     ("Update the site as soon as something changes and add new offers or news right away.",
      "Pages that stay current are read and shown again more often.")),
]
COPIED_AT = 0.4  # share of the new site's running text taken word for word from the current one


def pick_ideas(new: dict, lang: str, extra: list[dict], limit: int = 4) -> list[tuple[str, str]]:
    """Organisation-specific ideas first (from --ideas), then rewriting copied text, then the heaviest checks the new
    site still misses, then next steps (GROWTH): always `limit` ideas, also on a perfect score."""
    i = L[lang]
    out = [(x["title"], x.get("why", "")) for x in extra if x.get("lang", lang) == lang]
    if new.get("copied", 0) >= COPIED_AT:
        pct = round(100 * new["copied"])
        out.append(("Vul de overgenomen teksten aan met de feiten waar mensen naar vragen, te beginnen bij je "
                    "belangrijkste pagina's.", f"{pct}% van de lopende tekst komt woord voor woord van je huidige "
                    "website. Dat is prima: zo klopt alles bij de overstap. Winst zit in wat er nog ontbreekt.")
                   if lang == "nl" else
                   ("Add the facts people ask about to the copied texts, starting with your key pages.",
                    f"{pct}% of the running text comes word for word from your current website. That is fine: it "
                    "keeps every fact right at the switch. The gain is in what is still missing."))
    misses = sorted(((CHECKS[k][1] * (1 - v["score"]), k) for k, v in new["checks"].items() if v["score"] < 1),
                    reverse=True)
    out += [(CHECKS[k][4][i], "") for _, k in misses]
    missed = {k for _, k in misses}
    profile = new.get("profile", "local")
    out += [(g[2 + i][0], g[2 + i][1]) for g in GROWTH if profile in g[1] and g[0] not in missed]
    return list(dict.fromkeys(out))[:limit]


def bar_pair(old_v: int, new_v: int, t: dict, nums: bool = False) -> str:
    """Two labelled bars (current grey, new green); with `nums` a value column (grid of 3)."""
    def row(label, cls, v):
        return (f'<span>{label}</span><div class="bar {cls}"><i style="width:{v}%"></i></div>'
                + (f'<span class="num">{v}</span>' if nums else ""))
    return row(t["now"], "o", old_v) + row(t["new_short"], "n", new_v)


def render_compare(old: dict, new: dict, lang: str, name: str, rankings: dict | None, ai: list | None,
                   ideas: list[dict]) -> str:
    t, i, e = T[lang], L[lang], html.escape

    def ints(tt: dict) -> dict:  # scores may come from a reused JSON file: numbers only into the HTML
        return {"overall": int(tt["overall"]), "google": int(tt["google"]), "ai": int(tt["ai"]),
                "parts": {k: int(v) for k, v in tt["parts"].items()}}
    to, tn = ints(old["totals"]), ints(new["totals"])
    gain = tn["overall"] - to["overall"]
    title = t["title"] if gain >= 10 else t["title_up"] if gain > 0 else t["title_flat"]
    live = f' <span class="of">{t["live"]}</span>' if new.get("assume_indexable") else ""

    def channel(key: str) -> str:
        return (f'<div class="ch"><div class="k">{t[key]}</div><div class="nums"><span class="o">{to[key]}</span>'
                f'<span class="ar">→</span><span class="n">{tn[key]}</span><span class="of">/100</span>{live}</div>'
                f'<div class="pair">{bar_pair(to[key], tn[key], t)}</div></div>')
    so, sn = old.get("speed") or {}, new.get("speed") or {}
    speed = ""
    # one Lighthouse run of a slow old site swings 2-12 s: show load time only when it agrees with the speed score
    if so.get("lcp_s") and sn.get("lcp_s") and float(sn["lcp_s"]) <= float(so["lcp_s"]) and \
            float(sn.get("score", 1)) >= float(so.get("score", 0)):
        so, sn = {"lcp_s": float(so["lcp_s"])}, {"lcp_s": float(sn["lcp_s"])}
        x = so["lcp_s"] / sn["lcp_s"]
        fast = f' <span class="pill top3">{t["faster"].format(x=round(x))}</span>' if x >= 1.5 else ""
        speed = (f'<span>{t["speed"]}: <span class="old">{num(so["lcp_s"], lang)} s</span> → '
                 f'<b>{num(sn["lcp_s"], lang)} s</b>{fast}</span>')
    strip = (f'<div class="strip"><span>{t["overall"]}: <span class="old">{to["overall"]}</span> → '
             f'<b>{tn["overall"]}</b>/100</span>{speed}</div>')

    rows = []
    why = PART_WHY_ONLINE if new.get("profile") == "online" else {}
    for pt, label in PARTS.items():
        if pt not in tn["parts"] or pt == "speed":
            continue
        ov, nv = to["parts"].get(pt, 0), tn["parts"][pt]
        note = ""
        if nv < ov and pt == "languages" and "hreflang" in new["checks"]:
            k, n = new["checks"]["hreflang"]["detail"].split("/") if "/" in new["checks"]["hreflang"]["detail"] else ("", "")
            note = f'<div class="note2">{e(t["lang_note"].format(k=k, n=n))}</div>' if k else ""
        gain = (f'<span class="pill top3 gain">+{nv - ov}</span>' if nv - ov > 0 else
                f'<span class="pill no gain">{t["ok"]}</span>' if nv >= 95 else "")
        rows.append((nv - ov, f'<div class="part"><div><div class="name">{e(label[i])}</div>'
                              f'<div class="why">{e(why.get(pt, PART_WHY[pt])[i])}</div>{note}</div>'
                              f'<div class="bars">{bar_pair(ov, nv, t, nums=True)}{gain}</div></div>'))
    parts_html = "".join(h for _, h in sorted(rows, key=lambda r: -r[0]))

    measured = t["measured"].format(date=long_date(old["date"], lang))
    rank_html = ""
    if rankings and rankings.get("rows"):
        terms: dict[tuple, dict] = {}
        for r in rankings["rows"]:
            terms.setdefault((r["term"], r.get("lang", "")), {})[r["where"]] = r.get("position")

        def pill(p):
            if not p:
                return f'<span class="pill no">{t["out"]}</span>'
            return f'<span class="pill {"top3" if int(p) <= 3 else "mid"}">#{int(p)}</span>'

        def tag(tl):  # a term searched in the other language gets a small language tag
            return f' <span class="lang">{e(tl.upper())}</span>' if tl and tl != lang else ""
        body = "".join(f'<tr><td>{e(term)}{tag(tl)}</td><td class="r">{pill(w.get("google"))}</td>'
                       f'<td class="r">{pill(w.get("maps"))}</td></tr>' for (term, tl), w in terms.items())
        rank_html = (f'<h2>{t["today"]}</h2><p class="cap">{measured}</p><div class="scroll"><table><tr>'
                     f'<th>{t["term"]}</th><th class="r">{t["web"]}</th><th class="r">{t["maps"]}</th></tr>{body}</table>'
                     f'</div><p class="legend">{t["out_legend"]}</p>')
    ai_html = ""
    if ai:
        by_q: dict[str, list] = {}
        for a in ai:
            by_q.setdefault(a["question"], []).append(a)
        body = "".join(
            f'<div><span>“{e(q)}”</span><span class="engines">' + "".join(
                f'<span class="pill {"top3" if a["mentioned"] else "bad"}">{"✓" if a["mentioned"] else "✗"} '
                f'{e(a["engine"])}</span>' for a in answers) + "</span></div>" for q, answers in by_q.items())
        hits = sum(1 for a in ai if a["mentioned"])
        ai_html = (f'<h2>{t["ai_today"]}</h2><p class="cap">{t["ai_sum"].format(n=hits, m=len(ai))} '
                   f'✓ {t["mentioned"]} · ✗ {t["not_mentioned"]}</p><div class="ai">{body}</div>')
    ideas_html = "".join(f'<li><b>{e(a)}</b>{f"<span>{e(b)}</span>" if b else ""}</li>'
                         for a, b in pick_ideas(new, lang, ideas))
    all_ok = (f'<p class="cap">{e(t["all_ok"].format(n=len(new["checks"])))}</p>'
              if all(v["score"] >= 1 for v in new["checks"].values()) else "")
    em = new.get("embeds") or {}
    embed_html = (f'<div class="part"><div><div class="name">{e(t["embed"])}</div><div class="why">'
                  f'{e(t["embed_body"])}</div></div><div></div></div>'
                  if int(em.get("old", 0)) > int(em.get("new", 0))
                  and new["checks"].get("offer_facts", {}).get("score", 0) >= 0.5 else "")
    dl = new.get("dead_links") or {}
    dead_html = ""
    b = dl.get("broken") or []
    k = sum(1 for x in b if int(x.get("new_status", 0)) == 200)
    if k:  # only links we really catch: a preview on another path layout cannot show the rest yet
        rows = "".join(f'<tr><td>{e(x["path"])}</td><td>{e(t["dead_on"])} {e(x["on"])}</td><td class="r">'
                       f'<span class="pill {"top3" if int(x.get("new_status", 0)) == 200 else "bad"}">'
                       f'{t["dead_ok"] if int(x.get("new_status", 0)) == 200 else t["dead_no"]}</span></td></tr>'
                       for x in b[:60])
        dead_html = (f'<h2>{t["dead"]}</h2><p class="cap">{e(t["dead_body"].format(n=len(b), k=k))}</p>'
                     f'<details><summary>{t["dead_list"]} ({len(b)})</summary><div class="scroll"><table>{rows}'
                     f'</table></div></details>')
    notes = [(t["how"], t["method"].format(n=len(new["checks"])) + " " + measured), (t["honest"], t["promise"])]
    if new.get("assume_indexable"):
        notes.append((t["preview"], t["prelaunch"]))
    notes_html = "".join(f"<div><b>{e(a)}.</b> {e(b)}</div>" for a, b in notes)
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(name)} · {e(title)}</title>
<style>{CSS}</style></head><body><main>
<p class="eyebrow">{e(name)}</p><h1>{e(title)}</h1><p class="sub">{e(t["sub"])}</p>
<section class="channels">{channel("google")}{channel("ai")}</section>{strip}
<h2>{t["where"]}</h2><section>{embed_html}{parts_html}</section>
{rank_html}{ai_html}{dead_html}
<h2>{t["ideas"]}</h2>{all_ok}<ol class="ideas">{ideas_html}</ol>
<div class="notes">{notes_html}</div></main></body></html>"""


def render_monthly(h: dict, lang: str) -> str:
    """Monthly report from a history file (format in ../SKILL.md)."""
    t, e = T[lang], html.escape
    if not h.get("months"):
        raise SystemExit("history: 'months' is empty")
    months = [{**m, "google": int(m["google"]), "ai": int(m["ai"]),
               "rankings": {str(term): int(v) if v else None for term, v in m.get("rankings", {}).items()},
               "ai_mentions": [int(x) for x in m.get("ai_mentions", [0, 0])]} for m in h["months"]]
    last, first = months[-1], months[0]
    terms = list(dict.fromkeys(term for m in months for term in m["rankings"]))  # every term ever tracked
    k = {"nl": ("Maandrapport", "Je vindbaarheid deze maand", "Vermeld door AI-assistenten", "antwoorden",
                "Je plaats in Google per zoekterm", "sinds", "Wat we deze maand deden", "Volgende maand",
                "Voorbeeld met fictieve cijfers", "nieuw in top 20", "– = niet bij de eerste 20 resultaten",
                "Nieuwe website live"),
         "en": ("Monthly report", "Your findability this month", "Mentioned by AI assistants", "answers",
                "Your Google position per search term", "since", "What we did this month", "Next month",
                "Example with fictional figures", "new in top 20", "– = not in the first 20 results",
                "New website live")}[lang]
    W, H, P, LP = 300, 180, 24, 34  # LP: left padding for the 0/50/100 scale

    def chart(key: str, color: str, dash: str = "") -> str:
        xs = [LP + (W - LP - P) * j / max(len(months) - 1, 1) for j in range(len(months))]
        y = lambda v: H - 2 * P - (H - 3 * P) * v / 100  # noqa: E731 - bottom 2*P holds the month labels
        grid = "".join(f'<line x1="{LP}" x2="{W - P}" y1="{y(g):.0f}" y2="{y(g):.0f}" stroke="#eef1f4"/>'
                       f'<text x="{LP - 8}" y="{y(g) + 4:.0f}" font-size="10" text-anchor="end" fill="#8a96a3">{g}</text>'
                       for g in (0, 50, 100))
        launch = ""
        if h.get("launch_after") is not None and 0 <= int(h["launch_after"]) < len(months) - 1:
            j = int(h["launch_after"])
            lx = (xs[j] + xs[j + 1]) / 2
            launch = (f'<line x1="{lx:.0f}" x2="{lx:.0f}" y1="{P - 6}" y2="{y(0):.0f}" stroke="#0f7b5f" stroke-dasharray="3 3"/>'
                      f'<text x="{lx + 4:.0f}" y="{y(0) - 6:.0f}" font-size="10" fill="#0f7b5f">{e(k[11])}</text>')
        pts = " ".join(f"{x:.0f},{y(m[key]):.0f}" for x, m in zip(xs, months))
        dots = "".join(f'<circle cx="{x:.0f}" cy="{y(m[key]):.0f}" r="4" fill="{color}"/>'
                       f'<text x="{x:.0f}" y="{y(m[key]) - 9:.0f}" font-size="12" font-weight="700" text-anchor="middle" '
                       f'fill="#14212b">{m[key]}</text>' for x, m in zip(xs, months))
        labels = "".join(f'<text x="{x:.0f}" y="{H - 8}" font-size="13" text-anchor="middle" fill="#4f5d6a">{e(m["label"])}</text>'
                         for x, m in zip(xs, months))
        return (f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{e(t[key])}">{grid}{launch}{labels}'
                f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="3" stroke-dasharray="{dash}"/>'
                f'{dots}</svg>')
    charts = "".join(f'<div class="chart"><div class="k">{t[key]}</div>{chart(key, col)}</div>'
                     for key, col in (("google", "#2f6fb0"), ("ai", "#0f7b5f")))
    mid = range(1, len(months) - 1)

    def cell(p, j):
        cls = ' class="r mid-month"' if j in mid else ' class="r"'
        inner = '<span class="pill no">–</span>' if not p else f'<span class="pill {"top3" if p <= 3 else "mid"}">#{p}</span>'
        return f"<td{cls}>{inner}</td>"

    def move(term):
        a, b = first["rankings"].get(term), last["rankings"].get(term)
        if b and not a:
            return f'<span class="pill top3">{k[9]}</span>'
        if a and not b:
            return f'<span class="pill bad">{"uit top 20" if lang == "nl" else "out of top 20"}</span>'
        if a and b and b < a:
            return f'<span class="pill top3">▲ {a - b}</span>'
        if a and b and b > a:
            return f'<span class="pill bad">▼ {b - a}</span>'
        return '<span class="pill no">=</span>'
    head = "".join(f'<th class="r{" mid-month" if j in mid else ""}">{e(m["label"])}</th>' for j, m in enumerate(months))
    rows = "".join(f'<tr><td>{e(term)}</td><td class="r">{move(term)}</td>'
                   f'{"".join(cell(m["rankings"].get(term), j) for j, m in enumerate(months))}</tr>'
                   for term in terms)
    am = [m.get("ai_mentions", [0, 0]) for m in months]
    ai_cells = "".join(f'<span><b>{a[0]}</b>/{a[1]} <span class="s">{e(m["label"])}</span></span>'
                       for a, m in zip(am, months))
    wins = "".join(f"<li><b>{e(x)}</b></li>" for x in last.get("done", []))
    nexts = "".join(f"<li><b>{e(x)}</b></li>" for x in last.get("next", []))
    callout = f'<div class="callout"><b>{k[8]}.</b> {e(h.get("note", ""))}</div>' if h.get("sample") else ""
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(h["name"])} · {k[0]}</title>
<style>{CSS}</style></head><body><main>
<p class="eyebrow">{e(h["name"])} · {k[0]} {e(last["label"])}</p><h1>{k[1]}</h1>{callout}
<div class="minis"><div class="mini"><div class="k">{t["google"]}</div><div class="v">{last["google"]}<span class="s">/100</span></div>
<div class="s">{e(first["label"])} {first["google"]} → {e(last["label"])} {last["google"]}</div></div>
<div class="mini"><div class="k">{t["ai"]}</div><div class="v">{last["ai"]}<span class="s">/100</span></div>
<div class="s">{e(first["label"])} {first["ai"]} → {e(last["label"])} {last["ai"]}</div></div>
<div class="mini"><div class="k">{k[2]}</div><div class="v">{am[-1][0]}<span class="s"> / {am[-1][1]} {k[3]}</span></div>
<div class="s" style="display:flex;gap:10px;flex-wrap:wrap">{ai_cells}</div></div></div>
<section class="charts">{charts}</section>
<h2>{k[4]}</h2><div class="scroll"><table><tr><th>{t["term"]}</th><th class="r">{k[5]} {e(first["label"])}</th>{head}</tr>{rows}</table></div>
<p class="legend">{k[10]}</p>
<h2>{k[6]}</h2><ol class="ideas">{wins}</ol><h2>{k[7]}</h2><ol class="ideas">{nexts}</ol>
{"" if h.get("sample") else f'<div class="notes">{e(h.get("note", ""))}</div>'}</main></body></html>"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("compare", "score"):
        p = sub.add_parser(name)
        p.add_argument("urls", nargs=2 if name == "compare" else 1)
        p.add_argument("--lighthouse", action="store_true", help="mobile speed via pnpm dlx lighthouse + local Chrome")
        p.add_argument("--runs", type=int, default=3, choices=range(1, 8), metavar="1-7",
                       help="Lighthouse runs per site (median)")
        p.add_argument("--city", default="", help="town to look for in title/first lines (default: from schema)")
        p.add_argument("--json", help="write the raw scores here")
        p.add_argument("--profile", choices=["local", "online"], default="local",
                       help="online = active in many places (no single address/town): drops the local-business checks")
        if name == "compare":
            p.add_argument("--lang", choices=["nl", "en"], default="nl")
            p.add_argument("--name", required=True)
            p.add_argument("--out", required=True)
            p.add_argument("--assume-indexable", choices=["old", "new", "both"], help="treat a preview's noindex as off")
            p.add_argument("--rankings", help='{"rows":[{"term","where":"google|maps","position"}]}')
            p.add_argument("--ai-answers", help='[{"question","engine","mentioned":bool}]')
            p.add_argument("--ideas", help='[{"title","why","lang"}] organisation-specific ideas, shown first')
            p.add_argument("--reuse", action="store_true", help="reuse --json scores instead of re-crawling")
        else:
            p.add_argument("--assume-indexable", action="store_true")
    m = sub.add_parser("monthly")
    m.add_argument("history")
    m.add_argument("--lang", choices=["nl", "en"], default="nl")
    m.add_argument("--out", required=True)
    a = ap.parse_args()

    if a.cmd == "monthly":
        Path(a.out).write_text(render_monthly(json.loads(Path(a.history).read_text()), a.lang))
        print(a.out)
        return
    if a.cmd == "score":
        s = run_score(a.urls[0], a.assume_indexable, a.lighthouse, a.runs, a.city, profile=a.profile)
        out = json.dumps(s, indent=1, ensure_ascii=False)
        Path(a.json).write_text(out) if a.json else print(out)
        return
    if a.reuse and a.json and Path(a.json).exists():
        old, new = json.loads(Path(a.json).read_text())
    else:
        ai_flag = a.assume_indexable or ""
        c_new, c_old = crawl(a.urls[1]), crawl(a.urls[0])
        new = finish(c_new, ai_flag in ("new", "both"), a.lighthouse, a.runs, a.city, a.profile)
        city = a.city or new["checks"].get("place", {}).get("detail", "")  # same town for both sites
        old = finish(c_old, ai_flag in ("old", "both"), a.lighthouse, a.runs, city, a.profile)
        if old["speed"]["source"] != new["speed"]["source"]:  # Lighthouse failed for one: same method for both
            sys.stderr.write("speed: Lighthouse missing for one site, both measured by page weight\n")
            new = finish(c_new, ai_flag in ("new", "both"), False, 1, a.city, a.profile)
            old = finish(c_old, ai_flag in ("old", "both"), False, 1, city, a.profile)
        new["copied"] = copied_share(c_old, c_new)
        new["dead_links"] = dead_links(c_old, c_new["base"])
        new["embeds"] = {"old": embeds(c_old), "new": embeds(c_new), "pages": len(c_old["pages"])}
        if a.json:
            Path(a.json).write_text(json.dumps([old, new], indent=1, ensure_ascii=False))
    load = lambda f: json.loads(Path(f).read_text()) if f else None  # noqa: E731
    page = render_compare(old, new, a.lang, a.name, load(a.rankings), load(a.ai_answers), load(a.ideas) or [])
    Path(a.out).write_text(page)
    for label, s in (("old", old), ("new", new)):
        tt = s["totals"]
        print(f"{label}: overall {tt['overall']} · google {tt['google']} · ai {tt['ai']} · parts {tt['parts']}")
    print(f"copied from the current site: {round(100 * new.get('copied', 0))}% of the new site's running text")
    print(a.out)


if __name__ == "__main__":
    main()

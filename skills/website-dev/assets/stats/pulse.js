// ReplyPen visitor statistics. Loaded only when _data/site.yml sets `stats` (_includes/stats.html).
// Sends a pageview on load and the visible time when the page is hidden, to the fleet collector. Nothing is
// stored before analytics consent; with `stats: full` and that consent, two first-party cookies recognise
// returning visits. Recipe and privacy text: website-dev references/stats.md.
(() => {
  const meta = document.querySelector('meta[name="stats-config"]');
  if (!meta) return;
  const cfg = JSON.parse(meta.content);
  const nav = navigator;
  // Objection (GPC/DNT), automation, and anything but the production host (previews, localhost): send nothing.
  if (nav.globalPrivacyControl || nav.doNotTrack === "1" || nav.webdriver) return;
  const bare = (h) => h.replace(/^www\./, "");
  if (bare(location.hostname) !== bare(new URL(cfg.site_url).hostname)) return;

  const VID = "rp_vid", SID = "rp_sid";
  const analytics = () => !!(window.kaConsent && window.kaConsent.analytics);
  const readCookie = (n) => (document.cookie.match(new RegExp(`(?:^|; )${n}=([^;]*)`)) || [])[1] || "";
  const writeCookie = (n, v, maxAge) =>
    (document.cookie = `${n}=${v}; Max-Age=${maxAge}; Path=/; SameSite=Lax${location.protocol === "https:" ? "; Secure" : ""}`);
  const randomId = () => {
    const b = crypto.getRandomValues(new Uint8Array(16));
    return btoa(String.fromCharCode(...b)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  };
  // rp_vid: 13 months from first set, never extended. rp_sid: 30 minutes, renewed on every beacon.
  const counting = () => cfg.mode === "full" && analytics();
  const ids = () => {
    // `consent` mode measures only consented visitors, without cookies: the flag tells the report so.
    if (cfg.mode === "consent") return analytics() ? { c: 1 } : {};
    if (!counting()) return {};
    let vid = readCookie(VID);
    if (!vid) writeCookie(VID, (vid = randomId()), 13 * 30 * 86400);
    const sid = readCookie(SID) || randomId();
    writeCookie(SID, sid, 30 * 60);
    return { c: 1, vid, sid };
  };

  const q = new URLSearchParams(location.search);
  // cfg.path: the page's own permalink, written at build time (404.html: /404). Never location.pathname, query or
  // fragment: what a visitor typed or a link carried can hold personal data. Only the UTM values are read from the
  // query, and the collector keeps those only as short lowercase slug words.
  const base = { p: cfg.path || "/(other)", r: document.referrer, us: q.get("utm_source") || "", um: q.get("utm_medium") || "", uc: q.get("utm_campaign") || "" };
  const send = (extra) => {
    const body = JSON.stringify({ ...base, ...extra, ...ids() });
    if (!(nav.sendBeacon && nav.sendBeacon(cfg.endpoint, body))) {
      fetch(cfg.endpoint, { method: "POST", body, keepalive: true, mode: "no-cors" }).catch(() => {});
    }
  };

  const CAP = 30 * 60000; // visible time per pageview, across every hide/show
  let viewed = false, viewHadIds = false, visibleSince = null, reported = 0;
  const onVisibility = () => {
    if (cfg.mode === "consent" && !analytics()) return;
    if (document.visibilityState === "visible") {
      visibleSince = performance.now();
      if (!viewed) { viewed = true; viewHadIds = counting(); send({ k: "view" }); }
    } else if (viewed && visibleSince !== null) {
      const ms = Math.min(Math.round(performance.now() - visibleSince), CAP - reported);
      visibleSince = null;
      if (ms > 0) { reported += ms; send({ k: "leave", ms }); }
    }
  };
  document.addEventListener("visibilitychange", onVisibility);
  document.addEventListener("ka:consent", () => {
    if (!analytics()) {
      // Withdrawn or refused: our cookies go now (the banner's autoClear also removes them and reloads).
      writeCookie(VID, "", 0);
      writeCookie(SID, "", 0);
    }
    if (!viewed) onVisibility(); // `consent` mode: the first pageview waits for this choice
    // `full`, accepted on this page after its view went out without ids: send that view's consented twin once,
    // so the visit counts as a session; the host never counts it as a second pageview.
    else if (!viewHadIds && counting()) { viewHadIds = true; send({ k: "consent" }); }
  });
  onVisibility(); // a prerendered or background tab waits until it is shown
})();

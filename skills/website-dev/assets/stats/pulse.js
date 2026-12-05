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
  const ids = () => {
    if (cfg.mode !== "full" || !analytics()) return {};
    let vid = readCookie(VID);
    if (!vid) writeCookie(VID, (vid = randomId()), 13 * 30 * 86400);
    const sid = readCookie(SID) || randomId();
    writeCookie(SID, sid, 30 * 60);
    return { c: 1, vid, sid };
  };

  const q = new URLSearchParams(location.search);
  const base = { p: location.pathname, r: document.referrer, us: q.get("utm_source") || "", um: q.get("utm_medium") || "", uc: q.get("utm_campaign") || "" };
  const send = (extra) => {
    const body = JSON.stringify({ ...base, ...extra, ...ids() });
    if (!(nav.sendBeacon && nav.sendBeacon(cfg.endpoint, body))) {
      fetch(cfg.endpoint, { method: "POST", body, keepalive: true, mode: "no-cors" }).catch(() => {});
    }
  };

  let viewed = false, visibleSince = 0;
  const onVisibility = () => {
    if (cfg.mode === "consent" && !analytics()) return;
    if (document.visibilityState === "visible") {
      visibleSince = performance.now();
      if (!viewed) { viewed = true; send({ k: "view" }); }
    } else if (viewed && visibleSince) {
      send({ k: "leave", ms: Math.round(performance.now() - visibleSince) });
      visibleSince = 0;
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
  });
  onVisibility(); // a prerendered or background tab waits until it is shown
})();

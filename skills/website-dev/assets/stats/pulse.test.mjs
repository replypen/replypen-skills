// Zero-dependency check of pulse.js in a fake browser: `node --test skills/website-dev/assets/stats/`.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const SRC = readFileSync(new URL("./pulse.js", import.meta.url), "utf8");

function page({ mode = "full", path = "/", statsPath, consent } = {}) {
  const listeners = {};
  const sent = [];
  const jar = new Map();
  let now = 0;
  const document = {
    visibilityState: "visible",
    referrer: "https://www.google.be/",
    querySelector: () => ({
      content: JSON.stringify({ mode, endpoint: "https://e.test/v1/p", site_url: "https://www.example.be", ...(statsPath && { path: statsPath }) }),
    }),
    addEventListener: (type, f) => (listeners[type] ||= []).push(f),
  };
  Object.defineProperty(document, "cookie", {
    get: () => [...jar].map(([k, v]) => `${k}=${v}`).join("; "),
    set: (c) => {
      const [kv, ...attrs] = c.split("; ");
      const [k, v] = kv.split("=");
      if (attrs.includes("Max-Age=0")) jar.delete(k);
      else jar.set(k, v);
    },
  });
  const ctx = {
    document, crypto: globalThis.crypto, btoa, URL, URLSearchParams, JSON, Math, String, Uint8Array, RegExp,
    location: { hostname: "www.example.be", pathname: path, search: "", protocol: "https:" },
    navigator: { sendBeacon: (_u, body) => sent.push(JSON.parse(body)) },
    performance: { now: () => now },
    kaConsent: consent,
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  return {
    sent, jar, ctx,
    advance: (ms) => (now += ms),
    fire: (type) => (listeners[type] || []).forEach((f) => f()),
    hide() { document.visibilityState = "hidden"; this.fire("visibilitychange"); },
    show() { document.visibilityState = "visible"; this.fire("visibilitychange"); },
  };
}

test("the 404 page sends its fixed path, never the requested URL", () => {
  const p = page({ path: "/bevestig/jan.peeters@gmail.com", statsPath: "/404" });
  assert.equal(p.sent[0].p, "/404");
});

test("accepting on the first page upgrades its view once, without a second view", () => {
  const p = page();
  assert.deepEqual([p.sent[0].k, p.sent[0].vid], ["view", undefined]);
  p.ctx.kaConsent = { analytics: true };
  p.fire("ka:consent");
  const kinds = p.sent.map((e) => e.k);
  assert.deepEqual(kinds, ["view", "consent"]);
  assert.equal(p.sent[1].c, 1);
  assert.ok(p.sent[1].vid && p.sent[1].sid && p.jar.has("rp_vid"));
  p.fire("ka:consent"); // the banner fires again on a later change: no second upgrade
  assert.equal(p.sent.filter((e) => e.k === "consent").length, 1);
});

test("a visitor who already consented sends ids on the view and no upgrade", () => {
  const p = page({ consent: { analytics: true } });
  p.fire("ka:consent");
  assert.deepEqual(p.sent.map((e) => e.k), ["view"]);
  assert.ok(p.sent[0].vid);
});

test("baseline never upgrades", () => {
  const p = page({ mode: "baseline" });
  p.ctx.kaConsent = { analytics: true };
  p.fire("ka:consent");
  assert.deepEqual(p.sent.map((e) => e.k), ["view"]);
});

test("visible time is capped at 30 minutes per pageview, not per hide", () => {
  const p = page({ mode: "baseline" });
  p.advance(20 * 60000);
  p.hide();
  p.show();
  p.advance(20 * 60000);
  p.hide();
  const ms = p.sent.filter((e) => e.k === "leave").map((e) => e.ms);
  assert.deepEqual(ms, [20 * 60000, 10 * 60000]);
  p.show();
  p.advance(60000);
  p.hide(); // nothing left to report
  assert.equal(p.sent.filter((e) => e.k === "leave").length, 2);
});

test("consent mode flags its views consented, without setting cookies", () => {
  const p = page({ mode: "consent", consent: { analytics: true } });
  assert.deepEqual([p.sent[0].k, p.sent[0].c, p.sent[0].vid], ["view", 1, undefined]);
  assert.equal(p.jar.size, 0);
});

test("the beacon carries the build-time permalink, never the address bar", () => {
  const p = page({ path: "/bevestig/jan.peeters@gmail.com", statsPath: "/bevestig" });
  assert.equal(p.sent[0].p, "/bevestig");
  const q = page({ path: "/u/0475-12-34-56" }); // no permalink in the config: nothing from the URL either
  assert.equal(q.sent[0].p, "/(other)");
});

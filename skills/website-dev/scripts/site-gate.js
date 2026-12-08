// Password gate for a site that is not public yet (proposal, rebuild in progress). Edit in replypen/replypen-skills
// (skills/website-dev/scripts/site-gate.js) only; `site_gate.py on|off` copies it and switches it in wrangler.jsonc.
// Lives in .github/workflows/ on purpose: chat agents cannot edit that directory, and the deploy job checks it out
// next to wrangler.jsonc, so the gate stays as trusted as the deploy config itself. Actions ignores non-YAML files here.
//
// Password = site-access.json next to this file: the one source of truth, bundled into every deploy and branch
// preview, read by ReplyPen for its checks and screenshots. Low stakes by design (keeps bots out, makes an
// unfinished site feel private): fine in the private repo, never reused elsewhere. Why and how:
// https://github.com/replypen/replypen-skills/blob/main/skills/website-dev/references/password-gate.md
// Two ways in: the browser's password prompt (any username), or a link with ?toegang=<password>, which sets a cookie
// and redirects to the clean URL (one link in a proposal mail, no prompt). No password → closed, never open.
import access from "./site-access.json";

const COOKIE = "site_toegang";
const PARAM = "toegang";
const OPEN_PATHS = new Set(["/replypen-revision.json"]); // ReplyPen's deploy check reads it; holds only a commit sha.

const enc = new TextEncoder();

async function digest(value) {
  return new Uint8Array(await crypto.subtle.digest("SHA-256", enc.encode(value)));
}

// Comparing fixed-length digests keeps timingSafeEqual from leaking the password length.
async function matches(given, password) {
  if (typeof given !== "string") return false;
  return crypto.subtle.timingSafeEqual(await digest(given), await digest(password));
}

function hex(bytes) {
  return [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// Cookie value derived from the password: rotating the secret logs everyone out.
async function cookieValue(password, host) {
  return hex(await digest(`${host}\n${password}`));
}

function readCookie(request) {
  const header = request.headers.get("Cookie") || "";
  for (const part of header.split(";")) {
    const [k, ...v] = part.trim().split("=");
    if (k === COOKIE) return v.join("=");
  }
  return null;
}

function basicPassword(request) {
  const header = request.headers.get("Authorization") || "";
  if (!header.startsWith("Basic ")) return null;
  try {
    const decoded = new TextDecoder().decode(Uint8Array.from(atob(header.slice(6)), (c) => c.charCodeAt(0)));
    return decoded.slice(decoded.indexOf(":") + 1);
  } catch {
    return null;
  }
}

const PAGE = `<!doctype html><html lang="nl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex, nofollow"><title>Nog niet publiek</title>
<body style="font-family:system-ui,sans-serif;max-width:32rem;margin:15vh auto;padding:0 1rem;color:#1f2937;line-height:1.5">
<h1 style="font-size:1.4rem">Deze website is nog in ontwikkeling</h1>
<p>Ze is nog niet publiek en niet vindbaar in zoekmachines. Kreeg je een link of wachtwoord? Open de link opnieuw,
of herlaad de pagina en vul het wachtwoord in.</p></body></html>`;

function denied(status = 401) {
  const headers = {
    "Content-Type": "text/html; charset=utf-8",
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex, nofollow",
  };
  if (status === 401) headers["WWW-Authenticate"] = 'Basic realm="Website in ontwikkeling", charset="UTF-8"';
  return new Response(PAGE, { status, headers });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (OPEN_PATHS.has(url.pathname)) return env.ASSETS.fetch(request);

    const password = typeof access?.password === "string" ? access.password.trim() : "";
    if (!password) return denied(503);

    const expected = await cookieValue(password, url.host);
    const fromLink = url.searchParams.get(PARAM);
    if (fromLink !== null) {
      if (!(await matches(fromLink, password))) return denied();
      url.searchParams.delete(PARAM);
      return new Response(null, {
        status: 302,
        headers: {
          Location: url.pathname + url.search + url.hash,
          "Set-Cookie": `${COOKIE}=${expected}; Path=/; Max-Age=2592000; HttpOnly; Secure; SameSite=Lax`,
          "Cache-Control": "no-store",
        },
      });
    }

    if (!(await matches(readCookie(request), expected)) && !(await matches(basicPassword(request), password))) {
      return denied();
    }
    const response = await env.ASSETS.fetch(request);
    // Gated responses may sit in the visitor's browser cache, never in a shared one.
    const out = new Response(response.body, response);
    const cache = out.headers.get("Cache-Control") || "";
    out.headers.set("Cache-Control", cache.includes("public") ? cache.replace("public", "private") : "private, no-cache");
    return out;
  },
};

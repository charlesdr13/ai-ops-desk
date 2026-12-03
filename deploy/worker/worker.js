// Public front door on workers.dev. Forwards every request to the app (ORIGIN) and names the visitor,
// so the app's per-visitor limit still works behind a proxy. ORIGIN and PROXY_SECRET are Worker secrets;
// PROXY_SECRET must equal the app's PROXY_SECRET. Deploy: npx wrangler deploy (then wrangler secret put each).
export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.hostname.startsWith("ai-ops-desk.")) {  // old name: send visitors and shared links to the new one
      url.hostname = url.hostname.replace("ai-ops-desk.", "devfolio.");
      return Response.redirect(url, 302);  // shortcut: 302 so it can be undone; switch to 301 once the new name is settled
    }
    const origin = new URL(env.ORIGIN);
    url.protocol = origin.protocol;
    url.host = origin.host;
    const headers = new Headers(req.headers);
    headers.set("x-visitor-ip", req.headers.get("cf-connecting-ip") || "");
    headers.set("x-proxy-secret", env.PROXY_SECRET);
    return fetch(url, { method: req.method, headers, body: req.body, redirect: "manual" });
  },
};

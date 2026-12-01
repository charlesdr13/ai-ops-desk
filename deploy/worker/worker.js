// Public front door on workers.dev. Forwards every request to the app (ORIGIN) and names the visitor,
// so the app's per-visitor limit still works behind a proxy. ORIGIN and PROXY_SECRET are Worker secrets;
// PROXY_SECRET must equal the app's PROXY_SECRET. Deploy: npx wrangler deploy (then wrangler secret put each).
export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const origin = new URL(env.ORIGIN);
    url.protocol = origin.protocol;
    url.host = origin.host;
    const headers = new Headers(req.headers);
    headers.set("x-visitor-ip", req.headers.get("cf-connecting-ip") || "");
    headers.set("x-proxy-secret", env.PROXY_SECRET);
    return fetch(url, { method: req.method, headers, body: req.body, redirect: "manual" });
  },
};

// Lagrer appen og alle ukeplanene på telefonen, så de virker uten nett.
const SKALL = "ukeplaner-skall-v1";
const PLANER = "ukeplaner-planer";
const FILER = ["./", "index.html", "app.js", "stil.css", "manifest.json", "ikon.svg", "ikon-192.png", "ikon-512.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(SKALL).then((c) => c.addAll(FILER)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) if (k !== SKALL && k !== PLANER) await caches.delete(k);
    await self.clients.claim();
    await oppdaterPlaner();
  })());
});

async function oppdaterPlaner() {
  const r = await fetch("data.json", { cache: "no-cache" });
  if (!r.ok) return;
  const kopi = r.clone();
  const data = await r.json();
  const c = await caches.open(PLANER);
  await c.put("data.json", kopi);
  const trengs = new Set(["data.json"]);
  for (const liste of Object.values(data.planer || {}))
    for (const p of liste) for (const s of p.sider) trengs.add("planer/" + s);
  for (const navn of trengs) {
    if (navn === "data.json") continue;
    if (!(await c.match(navn))) { try { await c.add(navn); } catch (_) {} }
  }
  for (const req of await c.keys()) {
    const sti = new URL(req.url).pathname.split("/").slice(-2).join("/");
    const kort = sti.startsWith("planer/") ? sti : sti.split("/").pop();
    if (!trengs.has(kort)) await c.delete(req);
  }
}

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.origin !== location.origin || e.request.method !== "GET") return;
  if (url.pathname.endsWith("/data.json")) {
    // Nett først, lagret kopi når telefonen er uten nett. Hent nye bilder i bakgrunnen.
    e.respondWith((async () => {
      try {
        const r = await fetch(e.request, { cache: "no-cache" });
        if (r.ok) { (await caches.open(PLANER)).put("data.json", r.clone()); e.waitUntil(oppdaterPlaner().catch(() => {})); }
        return r;
      } catch (_) {
        return (await caches.open(PLANER)).match("data.json");
      }
    })());
    return;
  }
  if (url.pathname.includes("/planer/")) {
    e.respondWith((async () => {
      const c = await caches.open(PLANER);
      const lagret = await c.match(e.request);
      if (lagret) return lagret;
      const r = await fetch(e.request);
      if (r.ok) c.put(e.request, r.clone());
      return r;
    })());
    return;
  }
  // Appen selv: nett først (så oppdateringer kommer), ellers lagret.
  e.respondWith((async () => {
    try {
      const r = await fetch(e.request);
      if (r.ok) (await caches.open(SKALL)).put(e.request, r.clone());
      return r;
    } catch (_) {
      return (await caches.match(e.request)) || (await caches.match("index.html"));
    }
  })());
});

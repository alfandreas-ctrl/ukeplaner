"use strict";
// Ukeplaner – viser barnas ukeplaner. Navn lagres bare på denne telefonen.
// Oppsettlenke: …/#oppsett=Adele:6,Markus:8&meg=Adele
//   tallet er trinnet i skoleåret som står i data.json («skolear»).

const LAGER = "ukeplaner-oppsett";
let data = null;
let valgt = null;      // "alle" eller trinn-nøkkel i skoleåret
let uke = null;        // {aar, uke}

// ---------- datoer ----------
function isoUke(d) {
  const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  const dag = t.getUTCDay() || 7;
  t.setUTCDate(t.getUTCDate() + 4 - dag);
  const start = new Date(Date.UTC(t.getUTCFullYear(), 0, 1));
  return { aar: t.getUTCFullYear(), uke: Math.ceil(((t - start) / 86400000 + 1) / 7) };
}
function mandag(u) {
  const j4 = new Date(Date.UTC(u.aar, 0, 4));
  const d = new Date(j4);
  d.setUTCDate(j4.getUTCDate() - ((j4.getUTCDay() || 7) - 1) + (u.uke - 1) * 7);
  return d;
}
function flytt(u, n) { const d = mandag(u); d.setUTCDate(d.getUTCDate() + 7 * n); return isoUke(new Date(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate())); }
function sammenlign(a, b) { return a.aar - b.aar || a.uke - b.uke; }
function datoTekst(u) {
  const fra = mandag(u), til = new Date(fra); til.setUTCDate(fra.getUTCDate() + 4);
  const f = (d) => d.getUTCDate() + "." + (d.getUTCMonth() + 1) + ".";
  return f(fra) + "–" + f(til);
}
function skolearStart(d) { return d.getMonth() >= 7 ? d.getFullYear() : d.getFullYear() - 1; }

// ---------- oppsett ----------
function lesOppsett() {
  const h = new URLSearchParams(location.hash.slice(1));
  if (h.has("oppsett")) {
    const barn = h.get("oppsett").split(",").map((s) => {
      const [navn, t] = s.split(":");
      return { navn: decodeURIComponent(navn).trim(), trinn: parseInt(t, 10) };
    }).filter((b) => b.navn && b.trinn);
    const o = { barn, meg: h.get("meg") || "" };
    localStorage.setItem(LAGER, JSON.stringify(o));
    history.replaceState(null, "", location.pathname);
    return o;
  }
  try { return JSON.parse(localStorage.getItem(LAGER)) || null; } catch { return null; }
}

function barnaNå(oppsett) {
  // Hvert barn rykker opp ett trinn hvert skoleår.
  const flyttet = skolearStart(new Date()) - data.skolear;
  const liste = oppsett && oppsett.barn.length
    ? oppsett.barn.map((b) => ({ navn: b.navn, trinn: b.trinn + flyttet }))
    : data.trinn_i_skolear.map((t) => ({ navn: (t + flyttet) + ". trinn", trinn: t + flyttet }));
  return liste.filter((b) => b.trinn >= 1 && b.trinn <= 10);
}

// ---------- tegning ----------
const $ = (id) => document.getElementById(id);

function planerFor(trinn) { return (data.planer[String(trinn)] || []); }

function standardUke(barn) {
  const nå = new Date();
  let u = isoUke(nå);
  const dag = nå.getDay();
  // Lørdag og søndag: vis neste uke hvis den er lagt ut
  if (dag === 6 || dag === 0) {
    const n = flytt(u, 1);
    if (barn.some((b) => planerFor(b.trinn).some((p) => p.aar === n.aar && p.uke === n.uke))) u = n;
  }
  return u;
}

function tegnFaner(barn, oppsett) {
  const nav = $("faner");
  nav.innerHTML = "";
  const valg = [{ id: "alle", tekst: "Alle" }].concat(barn.map((b) => ({ id: String(b.trinn), tekst: b.navn })));
  if (barn.length < 2) valg.shift();
  for (const v of valg) {
    const knapp = document.createElement("button");
    knapp.textContent = v.tekst;
    knapp.setAttribute("aria-pressed", String(v.id === valgt));
    knapp.onclick = () => { valgt = v.id; tegn(); };
    nav.appendChild(knapp);
  }
}

function tegnBarn(b, u, visNavn) {
  const sek = document.createElement("section");
  sek.className = "barn";
  const plan = planerFor(b.trinn).find((p) => p.aar === u.aar && p.uke === u.uke);
  if (visNavn) {
    const h = document.createElement("h2");
    h.append(b.navn);
    const s = document.createElement("small"); s.textContent = b.trinn + ". trinn"; h.append(s);
    sek.appendChild(h);
  }
  if (!plan) {
    const p = document.createElement("p");
    p.className = "info";
    p.textContent = "Ingen ukeplan for uke " + u.uke + " ennå.";
    sek.appendChild(p);
    return sek;
  }
  for (const s of plan.sider) {
    const a = document.createElement("a");
    a.href = "planer/" + s;
    const img = document.createElement("img");
    img.className = "side"; img.loading = "lazy"; img.alt = b.navn + ", uke " + plan.uke;
    img.src = "planer/" + s;
    a.appendChild(img);
    sek.appendChild(a);
  }
  const k = document.createElement("p");
  k.style.cssText = "margin:0 4px;font-size:.8rem";
  k.innerHTML = '<a href="' + plan.kilde + '" target="_blank" rel="noopener">Åpne original hos skolen</a>';
  sek.appendChild(k);
  return sek;
}

function tegn() {
  const oppsett = lesOppsett();
  const barn = barnaNå(oppsett);
  if (!valgt || (valgt !== "alle" && !barn.some((b) => String(b.trinn) === valgt))) {
    const meg = oppsett && oppsett.meg && barn.find((b) => b.navn.toLowerCase() === oppsett.meg.toLowerCase());
    valgt = meg ? String(meg.trinn) : (barn.length > 1 ? "alle" : String(barn[0] && barn[0].trinn));
  }
  if (!uke) uke = standardUke(barn);
  tegnFaner(barn, oppsett);

  const vises = valgt === "alle" ? barn : barn.filter((b) => String(b.trinn) === valgt);
  const alleUker = vises.flatMap((b) => planerFor(b.trinn)).map((p) => ({ aar: p.aar, uke: p.uke }));
  alleUker.push(isoUke(new Date()));
  alleUker.sort(sammenlign);
  const først = alleUker[0], sist = alleUker[alleUker.length - 1];
  $("forrige").disabled = sammenlign(uke, først) <= 0;
  $("neste").disabled = sammenlign(uke, sist) >= 0;
  const denne = isoUke(new Date());
  const merk = sammenlign(uke, denne) === 0 ? "denne uka" : sammenlign(uke, flytt(denne, 1)) === 0 ? "neste uke" : sammenlign(uke, flytt(denne, -1)) === 0 ? "forrige uke" : "";
  $("uketittel").innerHTML = "Uke " + uke.uke + "<small>" + (merk ? merk + " · " : "") + datoTekst(uke) + "</small>";

  const main = $("innhold");
  main.innerHTML = "";
  for (const b of vises) main.appendChild(tegnBarn(b, uke, valgt === "alle"));

  const oppd = data.oppdatert ? new Date(data.oppdatert) : null;
  $("bunn").innerHTML = (navigator.onLine ? "" : '<span class="av">Uten nett – viser lagret kopi. </span>') +
    (oppd ? "Sist sjekket hos skolen: " + oppd.toLocaleString("nb-NO", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "");
}

$("forrige").onclick = () => { uke = flytt(uke, -1); tegn(); scrollTo(0, 0); };
$("neste").onclick = () => { uke = flytt(uke, 1); tegn(); scrollTo(0, 0); };
addEventListener("hashchange", () => { valgt = null; tegn(); });
addEventListener("online", () => data && tegn());
addEventListener("offline", () => data && tegn());

async function start() {
  try {
    const r = await fetch("data.json", { cache: "no-cache" });
    data = await r.json();
  } catch (e) {
    $("innhold").innerHTML = '<p class="info">Fikk ikke hentet ukeplanene. Prøv igjen når telefonen har nett.</p>';
    return;
  }
  tegn();
}

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js").catch(() => {});
}
start();

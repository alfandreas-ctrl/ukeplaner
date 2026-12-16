#!/usr/bin/env python3
"""Henter ukeplaner fra Høvåg skole og lager bilder + docs/data.json.

Kjøres av GitHub Actions hver dag. Bare standardbiblioteket + pdftoppm.

Kilder per trinn (funnet automatisk, også etter nytt skoleår):
  1. Trinnsiden på hovagskole.no (menyen «6.trinn» osv.)
  2. Direkte PDF-lenker der som heter «Uke NN»
  3. Google Drive-mapper som trinnsiden lenker til («Ukebrev …»)
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

ROT = Path(__file__).resolve().parent.parent
DOCS = ROT / "docs"
PLANER = DOCS / "planer"
DATA = DOCS / "data.json"
KONFIG = json.loads((ROT / "konfig.json").read_text(encoding="utf-8"))

SKOLE = KONFIG["skole_url"].rstrip("/")
UA = "Mozilla/5.0 (ukeplaner; familiebruk)"
DAGER_BAK = 35   # behold planer for uker som startet inntil så mange dager siden
DAGER_FREM = 21  # og uker inntil så langt fram


def logg(*a):
    print(*a, file=sys.stderr, flush=True)


def hent(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def hent_tekst(url: str) -> str:
    return hent(url).decode("utf-8", errors="replace")


def lenker(side: str):
    for m in re.finditer(r'<a\b[^>]*href="([^"]*)"[^>]*>(.*?)</a>', side, re.S | re.I):
        tekst = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        yield html.unescape(m.group(1)), tekst, m.group(0)


def skolear_start(idag: dt.date) -> int:
    return idag.year if idag.month >= 8 else idag.year - 1


def mandag(aar: int, uke: int) -> dt.date:
    return dt.date.fromisocalendar(aar, uke, 1)


def aar_for_uke(uke: int, idag: dt.date) -> int:
    """Velg året som gjør uka nærmest i dag."""
    beste = None
    for aar in (idag.year - 1, idag.year, idag.year + 1):
        try:
            d = mandag(aar, uke)
        except ValueError:
            continue
        avst = abs((d - idag).days)
        if beste is None or avst < beste[0]:
            beste = (avst, aar)
    return beste[1]


UKE_RE = re.compile(r"\buke\s*[-_.]?\s*(\d{1,2})\b", re.I)


def finn_trinnsider() -> dict[int, str]:
    forside = hent_tekst(SKOLE + "/")
    sider: dict[int, str] = {}
    for href, tekst, _ in lenker(forside):
        m = re.fullmatch(r"(\d{1,2})\s*\.?\s*trinn", tekst, re.I)
        if m and "pageID=" in href:
            sider[int(m.group(1))] = urllib.parse.urljoin(SKOLE + "/", href)
    return sider


def drive_mappe_id(url: str) -> str | None:
    m = re.search(r"drive\.google\.com/drive/(?:u/\d+/)?folders/([A-Za-z0-9_-]+)", url)
    return m.group(1) if m else None


def les_drive_mappe(mappe: str) -> list[dict]:
    """Leser en delt («alle med lenken») Drive-mappe uten innlogging."""
    side = hent_tekst(f"https://drive.google.com/embeddedfolderview?id={mappe}")
    ut = []
    for m in re.finditer(r'<div class="flip-entry" id="entry-([A-Za-z0-9_-]+)".*?<div class="flip-entry-title">(.*?)</div>', side, re.S):
        fid, navn = m.group(1), html.unescape(m.group(2)).strip()
        blokk = m.group(0)
        if "/folders/" in blokk:
            ut.append({"navn": navn, "mappe": fid, "typ": "mappe"})
            continue
        if "docs.google.com/document" in blokk:
            url = f"https://docs.google.com/document/d/{fid}/export?format=pdf"
            typ = "gdoc"
        else:
            url = f"https://drive.google.com/uc?export=download&id={fid}"
            typ = "pdf" if navn.lower().endswith(".pdf") else "fil"
        ut.append({"navn": navn, "url": url, "typ": typ, "vis": f"https://drive.google.com/file/d/{fid}/view"})
    return ut


def kandidater(trinn: int, side_url: str, idag: dt.date) -> list[dict]:
    side = hent_tekst(side_url)
    funnet = []
    for href, tekst, rå in lenker(side):
        full = urllib.parse.urljoin(side_url, href)
        mappe = drive_mappe_id(full)
        if mappe:
            try:
                filer = les_drive_mappe(mappe)
            except Exception as e:  # noqa: BLE001
                logg(f"  {trinn}. trinn: klarte ikke lese Drive-mappe {mappe}: {e}")
                continue
            # Ta også med undermapper for gamle ukebrev
            for u in [f for f in filer if f["typ"] == "mappe"]:
                if re.search(r"gaml|tidliger|arkiv", u["navn"], re.I):
                    try:
                        filer += les_drive_mappe(u["mappe"])
                    except Exception as e:  # noqa: BLE001
                        logg(f"  {trinn}. trinn: klarte ikke lese «{u['navn']}»: {e}")
            logg(f"  {trinn}. trinn: Drive-mappe «{tekst}» har {len(filer)} elementer")
            for f in filer:
                if f["typ"] == "mappe":
                    continue
                m = UKE_RE.search(f["navn"])
                if not m or f["typ"] == "fil":
                    continue
                uke = int(m.group(1))
                funnet.append({"uke": uke, "aar": aar_for_uke(uke, idag), "url": f["url"],
                               "vis": f["vis"], "prio": 2 if f["typ"] == "pdf" else 1,
                               "navn": f["navn"]})
            continue
        m = UKE_RE.match(tekst)
        if m and re.search(r"\.pdf($|\?)", full, re.I):
            uke = int(m.group(1))
            aar = aar_for_uke(uke, idag)
            # Bruk opplastingsdato i stien (/files/ÅÅÅÅ/MM/) for å unngå gamle planer
            p = re.search(r"/files/(\d{4})/(\d{2})/", full)
            if p:
                aar = aar_for_uke(uke, dt.date(int(p.group(1)), int(p.group(2)), 15))
            funnet.append({"uke": uke, "aar": aar, "url": full, "vis": full, "prio": 3, "navn": tekst})
    return funnet


def beskjær(kilde: Path, mål: Path):
    """Fjerner hvit marg rundt siden, så teksten blir større på mobilen."""
    try:
        from PIL import Image, ImageChops
    except ImportError:
        shutil.copy(kilde, mål)
        return
    im = Image.open(kilde).convert("RGB")
    grå = ImageChops.invert(im.convert("L")).point(lambda v: 255 if v > 25 else 0)
    boks = grå.getbbox()
    if not boks:  # helt blank side
        shutil.copy(kilde, mål)
        return
    m = 24
    boks = (max(0, boks[0] - m), max(0, boks[1] - m), min(im.width, boks[2] + m), min(im.height, boks[3] + m))
    im.crop(boks).save(mål, "JPEG", quality=82, optimize=False)


def pdf_til_bilder(pdf: bytes, mål: Path, prefiks: str) -> list[str]:
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "plan.pdf"
        p.write_bytes(pdf)
        subprocess.run(["pdftoppm", "-jpeg", "-jpegopt", "quality=82", "-scale-to", "1500",
                        str(p), str(Path(tmp) / "s")], check=True)
        sider = sorted(Path(tmp).glob("s*.jpg"))
        navn = []
        for i, s in enumerate(sider, 1):
            n = f"{prefiks}-{i}.jpg"
            beskjær(s, mål / n)
            navn.append(n)
        return navn


def main():
    idag = dt.date.fromisoformat(os.environ["IDAG"]) if os.environ.get("IDAG") else dt.date.today()
    start = skolear_start(idag)
    trinn_nå = [t + (start - KONFIG["skolear"]) for t in KONFIG["trinn"]]
    trinn_nå = [t for t in trinn_nå if 1 <= t <= KONFIG.get("hoyeste_trinn", 10)]
    logg(f"Dato {idag}, skoleår {start}/{start + 1}, trinn {trinn_nå}")

    gammel = json.loads(DATA.read_text(encoding="utf-8")) if DATA.exists() else {}
    gamle_planer = gammel.get("planer", {})
    PLANER.mkdir(parents=True, exist_ok=True)

    sider = finn_trinnsider()
    logg("Trinnsider:", sider)
    nye_planer: dict[str, list] = {}
    varsler = []
    for t in trinn_nå:
        nøkkel = str(t)
        tidligere = {(p["aar"], p["uke"]): p for p in gamle_planer.get(nøkkel, [])}
        if t not in sider:
            varsler.append(f"Fant ikke side for {t}. trinn")
            nye_planer[nøkkel] = list(tidligere.values())
            continue
        try:
            kand = kandidater(t, sider[t], idag)
        except Exception as e:  # noqa: BLE001
            varsler.append(f"{t}. trinn: feil ved henting: {e}")
            nye_planer[nøkkel] = list(tidligere.values())
            continue
        beste: dict[tuple, dict] = {}
        for k in kand:
            d = mandag(k["aar"], k["uke"])
            if not (idag - dt.timedelta(days=DAGER_BAK) <= d <= idag + dt.timedelta(days=DAGER_FREM)):
                continue
            nk = (k["aar"], k["uke"])
            if nk not in beste or k["prio"] > beste[nk]["prio"]:
                beste[nk] = k
        resultat = []
        for nk, k in sorted(beste.items()):
            aar, uke = nk
            try:
                pdf = hent(k["url"])
            except Exception as e:  # noqa: BLE001
                varsler.append(f"{t}. trinn uke {uke}: klarte ikke laste ned: {e}")
                if nk in tidligere:
                    resultat.append(tidligere[nk])
                continue
            if not pdf.startswith(b"%PDF"):
                varsler.append(f"{t}. trinn uke {uke}: fila var ikke PDF ({k['navn']})")
                if nk in tidligere:
                    resultat.append(tidligere[nk])
                continue
            sha = hashlib.sha256(pdf).hexdigest()[:16]
            gml = tidligere.get(nk)
            if gml and gml.get("sha") == sha and all((PLANER / s).exists() for s in gml["sider"]):
                resultat.append(gml)
                continue
            prefiks = f"t{t}-{aar}-{uke:02d}-{sha[:8]}"
            sidenavn = pdf_til_bilder(pdf, PLANER, prefiks)
            logg(f"  {t}. trinn uke {uke}: {'oppdatert' if gml else 'NY'} ({len(sidenavn)} sider)")
            resultat.append({"aar": aar, "uke": uke, "sha": sha, "sider": sidenavn,
                             "kilde": k["vis"], "navn": k["navn"],
                             "hentet": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")})
        # Behold eldre planer vi har fra før innenfor vinduet, selv om skolen har fjernet dem
        har = {(p["aar"], p["uke"]) for p in resultat}
        for nk, p in tidligere.items():
            if nk not in har and mandag(*nk) >= idag - dt.timedelta(days=DAGER_BAK):
                resultat.append(p)
        resultat.sort(key=lambda p: (p["aar"], p["uke"]))
        nye_planer[nøkkel] = resultat

    # Varsle hvis ingen plan for inneværende uke i skoletiden
    iy, iu, iv = idag.isocalendar()
    for t in trinn_nå:
        if iv <= 5 and not any(p["aar"] == iy and p["uke"] == iu for p in nye_planer.get(str(t), [])):
            varsler.append(f"{t}. trinn: ingen plan for denne uka (uke {iu})")

    # Rydd bort bilder som ikke brukes
    i_bruk = {s for ps in nye_planer.values() for p in ps for s in p["sider"]}
    for f in PLANER.glob("*.jpg"):
        if f.name not in i_bruk:
            f.unlink()

    data = {"skolear": KONFIG["skolear"], "trinn_i_skolear": KONFIG["trinn"],
            "planer": nye_planer, "varsler": varsler}
    if {k: v for k, v in data.items()} != {k: gammel.get(k) for k in data}:
        data["oppdatert"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
        DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        logg("data.json oppdatert")
    else:
        logg("Ingen endringer")
    for v in varsler:
        logg("VARSEL:", v)


if __name__ == "__main__":
    main()

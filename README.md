# Ukeplaner

Henter ukeplanene for Høvåg skole automatisk og viser dem i en enkel app som også virker uten nett.

- `scripts/hent.py` kjøres av GitHub Actions to ganger om dagen og legger bilder av planene i `docs/planer/`.
- `docs/` er nettsiden (GitHub Pages). Den lagres på telefonen når den åpnes.
- `konfig.json`: hvilke trinn som hentes i skoleåret som står der. Trinnene rykker opp automatisk hvert år i august.
- Barnas navn ligger ikke her. De settes på hver telefon med en oppsettlenke:
  `https://<adresse>/#oppsett=Navn1:6,Navn2:8&meg=Navn1` (tallet er trinnet i skoleåret i `konfig.json`).

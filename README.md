# FLOROMIN SRL — scraper peviitor.ro

Sursă publică: [9to5.ro](https://www.9to5.ro/companie/floromin-srl/), prin API-ul WordPress
public `https://www.9to5.ro/wp-json/wp/v2/job-listings?search=FLOROMIN&per_page=100`.
Fiecare anunț e validat pe pagina lui prin JSON-LD `JobPosting`; `robots.txt` permite
citirea paginilor (doar `/wp-admin/` e interzis).

## Verificări înainte de scraper

- ANAF: `4238804` — FLOROMIN SRL, înregistrată 08.07.1993, sediu în Poiana Stampei, Suceava.
- peviitor: `/v1/firme/company/?cif=4238804` nu are `scraperFile`.
- anti-dublare: `/v1/search/?company=FLOROMIN&page=1&rows=100` → 404 (0 joburi).
- ANOFM are un anunț vechi (expirat 31.10.2026); 9to5.ro are un anunț proaspăt
  (31.10.2026, valid până 30.11.2026), deci sursa e activă.

## Reguli

- numai GET public, fără autentificare;
- numai anunțurile cu `hiringOrganization` = FLOROMIN SRL;
- doar joburi publicate în ultimele 180 de zile și neexpirate;
- fără date personale (CV-uri, nume de recrutori, telefoane, e-mailuri);
- `python scraper.py` = dry run; `python scraper.py --upload` = trimitere către peviitor;
- teste: `python -m unittest discover tests -v`.

# Billive

[Español](README.md) · **English** · [Portfolio page](https://johangb.github.io/en/projects/billive.html)

![tests](https://github.com/JohanGB/billive/actions/workflows/pruebas.yml/badge.svg) ![Python](https://img.shields.io/badge/python-3.10%2B-3776AB) ![License](https://img.shields.io/badge/license-MIT-green)

[![The story of the project: what it is, how it works and where it got to](docs/historia.en.png)](https://johangb.github.io/en/projects/billive.html)

Turns Colombian **DIAN electronic invoices** (the ZIP files that arrive by email) and **bank
statements** into concrete answers: where the money went, how much really left your accounts,
how much you can deduct in income tax for the 1 % of purchases backed by e-invoices, and which
products went up in price. **Every figure is traceable** back to the raw file, its SHA-256
fingerprint, and the exact line or row it came from.

> Status: **v0.3 — phase 1 complete; first trained model, not approved yet (suggestions only)**. Bank templates:
> AV Villas (credit card), Bancolombia, BBVA, Caja Social, Nequi, Nu account and Nu card. Not tax or financial advice.
> Personal data never leaves the local folder: `data/raw`, `data/procesado` and the manifest are git-ignored.
> Formerly Factura Viva; the Python package keeps the name `factura_viva`.

## What it answers today

| Question | How | Evidence |
|---|---|---|
| Were my invoices read correctly? | ZIP → `AttachedDocument` XML → UBL 2.1 invoice; de-duplicated by CUFE | 9 checks per invoice: lines + taxes = total, CUFE, DIAN validation |
| Were my statements read correctly? | One template per bank; generic reader for new banks | Opening balance + movements = closing balance; otherwise sent to a review queue |
| Where did the money go? | Rule-based categories, recording which rule decided | Dashboard with the source table under every chart |
| What do my accounts cost? | 4x1000 tax, fees, their VAT, card fees and withholdings, per account and month | 15 of 15 totals match a hand-kept accounting workbook |
| How much really left my accounts? | Statement outflows minus transfers between my own products | Every movement keeps its PDF page and row |
| How much can I deduct? | 1 % of e-invoiced purchases, capped at 240 UVT (art. 336-5, Tax Code) | Status and reason per invoice; rules in `config/renta.yaml` with source and verification status |
| What got more expensive? | Same product and issuer, current price vs. previous median | Needs two purchases on different dates |

## Run it

```bash
pip install -e ".[dev]"
python ejemplos/demo_sintetico.py   # full demo with synthetic data, opens the dashboard
python -m factura_viva --abrir      # with your own files in data/raw/
pytest -q                           # 168 tests (163 pass in CI, 5 skipped: private data or Windows only)
```

Password-protected PDFs: requested at the prompt, or stored encrypted with your Windows account, outside the
project (`python -m factura_viva.claves guardar propios`). `python -m factura_viva.auto` refreshes everything only when files change.

## Architecture

```mermaid
flowchart LR
  Z[ZIP invoices] --> L[facturas/lector.py<br/>UBL 2.1]
  L --> C[facturas/conciliacion.py<br/>9 checks]
  P[PDF statements] --> K[extractos/catalogo.py]
  K --> T[plantillas/ one file per bank]
  K --> G[generico.py]
  T --> V[extractos/validacion.py<br/>balances]
  G --> V
  V -- does not reconcile --> Q[review queue]
  C --> X[pagos.py invoice ↔ movement]
  V --> X
  C --> CAT[categorias.py YAML rules]
  X --> R[renta.py 1 % deduction]
  C --> A[alertas.py price increases]
  CAT & R & A & V --> TB[tablero.html]
  M[manifiesto.py SHA-256] -.-> TB
```

Adding a bank = dropping one file in `src/factura_viva/extractos/plantillas/` that defines `LECTOR`.
The catalog discovers it automatically.

**Into MyCents.** Every run writes `data/procesado/mycents.csv`, which [MyCents](https://github.com/JohanGB/App_HomeFinance)
imports from its menu: one row per movement that counts as spending, adding up to the reported real spending. Each row
carries a reference, so importing again never duplicates.

## Principles

1. **Traceability** — every row carries source file, SHA-256, line/row and code version.
2. **Immutable raw data** — if a raw file changes, the pipeline stops.
3. **Privacy** — nothing leaves the folder; account numbers are kept as last four digits only.
4. **Better to abstain than to be wrong** — ambiguous matches are not assigned; unseen cases go to review.
5. **Rules as data** — tax rules, categories and tolerances live in versioned YAML.

## Limitations

- The trained model **did not beat the baseline** and decides no figures: on 85 test texts, rules + model get 39 % right and
  "the issuer's usual category" 36 % (95 % CI of the difference: −8 to +14 points). Categories in use come from rules.
- Price alerts need two purchases of the same product on different dates.
- Banks without a template go through the generic reader and, if the balance cannot be proven, to review.
- Not tax or financial advice.

## Roadmap (phase 2+)

- More of my own invoices for a fresh test of the categorizer, which fails mostly on new issuers.
- Product normalization, association rules and monthly spending forecasts: 47 invoices over 31 months so far, but
  32 come from the same mobile carrier, so more issuers and products are needed.

Docs (Spanish): [decisions](docs/decisiones.md) · [assumptions](docs/supuestos.md) · [AI usage](docs/uso_de_ia.md)

---
Personal portfolio project by **Johan Esteban García Bautista** · MIT License

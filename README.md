# invoice-chaser

**Offline-first PDF invoice renamer, overdue receivables ledger, and human-gated follow-up drafter** — built for freelancers and small businesses who email PDF invoices instead of paying 3% card fees.

Zero external Python dependencies · Zero cloud uploads · Zero monthly subscriptions · Works in **EN & TR**.

## The Problem (Directly From Freelancers & Small Businesses)

1. Vendor & client invoices arrive as messy filenames (`scan_final_2.pdf`, `doc001.pdf`).
2. Static spreadsheets forget overdue invoices — thousands sit uncollected.
3. Nobody trusts autonomous AI bots to email clients directly without human approval.

## What `invoice-chaser` Does

- **Smart Local PDF/Text Parser (`pdftotext`)**: Extracts invoice number, counterparty, issue/due date (`Net 15`/`Net 30`), amount, currency (`USD`, `EUR`, `GBP`, `TRY`), email, and IBAN/reference.
- **Accountant-Ready Renaming**: `2026-12-01_Acme-Corp_INV-2026-042_USD-1250.00.pdf`.
- **SQLite Ledger & Excel-Ready CSV Export**: Computes `paid` / `pending` / `overdue` and exact `days_overdue` across multiple currencies.
- **"Drafts, Not Sends" Follow-Up Emails**: Generates escalating RFC 5322 `.eml` drafts (`friendly` 1–7d → `firm` 8–21d → `final` 22+d) in English or Turkish.
- **Local Web UI**: Dark zero-cloud dashboard on `127.0.0.1:8795`.

## Quick Start

```bash
# Requirements: Python 3.10+ and poppler-utils (for pdftotext)
pip install -e .

# Scan & rename a folder of PDF invoices + export CSV ledger
invoice-chaser scan ./invoices --rename --csv receivables.csv

# Generate .eml follow-up drafts (EN or TR) — review before sending
invoice-chaser chase --db invoices.sqlite --out drafts/ --lang en

# Mark an invoice paid
invoice-chaser paid INV-2026-042

# Launch local Web UI
invoice-chaser web --port 8795
```

## Run Tests

```bash
python3 -m unittest discover -s tests -v
```

## Open-Core vs Pro

- **Free (MIT):** CLI parser, renamer, SQLite ledger, CSV export, `.eml` draft generator.
- **Pro ($29 one-time, coming soon):** Desktop bundle, watch-folder automation & custom branded email templates. Follow [@hexaforge_ai](https://x.com/hexaforge_ai).

## License

MIT © 2026 HexaForge ([i42239059-wq](https://github.com/i42239059-wq))

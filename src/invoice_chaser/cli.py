"""Command-line interface for invoice-chaser."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .chaser import export_drafts
from .ledger import InvoiceLedger
from .parser import scan_folder


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="invoice-chaser",
        description="Offline-first PDF invoice renamer, overdue ledger & human-gated follow-up drafter.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sc = sub.add_parser("scan", help="Scan a folder of PDF/TXT invoices and update ledger")
    sc.add_argument("folder", type=Path, help="Folder containing invoice PDF/TXT files")
    sc.add_argument("--rename", action="store_true", help="Safely rename files to accountant-ready format")
    sc.add_argument("--csv", type=Path, default=None, help="Optional CSV export path")
    sc.add_argument("--db", type=Path, default=Path("invoices.sqlite"), help="SQLite ledger path")
    sc.add_argument("--json", action="store_true", help="Output JSON summary")

    ch = sub.add_parser("chase", help="Generate .eml follow-up drafts (never auto-sends)")
    ch.add_argument("--db", type=Path, default=Path("invoices.sqlite"), help="SQLite ledger path")
    ch.add_argument("--out", type=Path, default=Path("drafts"), help="Output folder for .eml drafts")
    ch.add_argument("--lang", choices=["en", "tr"], default="en", help="Draft language")
    ch.add_argument("--sender", default="HexaForge Studio", help="Sender signature name")

    pd = sub.add_parser("paid", help="Mark an invoice as paid")
    pd.add_argument("invoice_number", help="Invoice number (e.g. INV-2026-001)")
    pd.add_argument("--db", type=Path, default=Path("invoices.sqlite"), help="SQLite ledger path")

    wb = sub.add_parser("web", help="Launch local zero-cloud Web UI")
    wb.add_argument("--port", type=int, default=8795, help="Localhost port (default 8795)")
    wb.add_argument("--db", type=Path, default=Path("invoices.sqlite"), help="SQLite ledger path")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.cmd == "scan":
        items = scan_folder(args.folder, rename=args.rename, dry_run=not args.rename)
        ledger = InvoiceLedger(args.db)
        for inv in items:
            ledger.upsert_invoice(inv)
        if args.csv:
            ledger.export_csv(args.csv)
        if args.json:
            print(json.dumps({"count": len(items), "invoices": items, "summary": ledger.summary_by_currency()}, indent=2))
        else:
            print(f"Scanned {len(items)} invoice(s) -> {args.db}")
            for inv in items:
                print(f"  {inv['invoice_number']} | {inv['counterparty']} | {inv['amount']:.2f} {inv['currency']} | due {inv['due_date']} -> {inv['suggested_filename']}")
        return 0

    if args.cmd == "chase":
        ledger = InvoiceLedger(args.db)
        files = export_drafts(ledger.list_invoices(), args.out, lang=args.lang, sender_name=args.sender)
        print(f"Generated {len(files) - 1} draft(s) in {args.out} (review before sending).")
        return 0

    if args.cmd == "paid":
        ledger = InvoiceLedger(args.db)
        ok = ledger.mark_paid(args.invoice_number)
        if not ok:
            print(f"Invoice not found: {args.invoice_number}", file=sys.stderr)
            return 1
        print(f"Marked PAID: {args.invoice_number.upper()}")
        return 0

    if args.cmd == "web":
        from .web import serve_web
        serve_web(port=args.port, db_path=args.db)
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())

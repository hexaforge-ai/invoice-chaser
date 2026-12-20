"""SQLite receivables ledger with aging/overdue calculation and CSV export."""
from __future__ import annotations

import csv
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any


class InvoiceLedger:
    def __init__(self, db_path: str | Path = "invoices.sqlite") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path))
        con.row_factory = sqlite3.Row
        return con

    def _init_db(self) -> None:
        with self._connect() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS invoices (
                    invoice_number TEXT PRIMARY KEY,
                    counterparty TEXT NOT NULL,
                    issue_date TEXT NOT NULL,
                    due_date TEXT NOT NULL,
                    amount REAL NOT NULL,
                    currency TEXT NOT NULL,
                    email TEXT DEFAULT '',
                    payment_ref TEXT DEFAULT '',
                    source_file TEXT DEFAULT '',
                    paid INTEGER DEFAULT 0,
                    paid_at TEXT DEFAULT '',
                    updated_at TEXT NOT NULL
                )
                """
            )

    def upsert_invoice(self, inv: dict[str, Any]) -> None:
        now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO invoices (
                    invoice_number, counterparty, issue_date, due_date,
                    amount, currency, email, payment_ref, source_file, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(invoice_number) DO UPDATE SET
                    counterparty=excluded.counterparty,
                    issue_date=excluded.issue_date,
                    due_date=excluded.due_date,
                    amount=excluded.amount,
                    currency=excluded.currency,
                    email=excluded.email,
                    payment_ref=excluded.payment_ref,
                    source_file=excluded.source_file,
                    updated_at=excluded.updated_at
                """,
                (
                    str(inv["invoice_number"]).strip().upper(),
                    str(inv.get("counterparty") or "Unknown Client"),
                    str(inv.get("issue_date") or date.today().isoformat()),
                    str(inv.get("due_date") or inv.get("issue_date") or date.today().isoformat()),
                    float(inv.get("amount") or 0.0),
                    str(inv.get("currency") or "USD").upper(),
                    str(inv.get("email") or ""),
                    str(inv.get("payment_ref") or ""),
                    str(inv.get("source_file") or ""),
                    now_s,
                ),
            )

    def mark_paid(self, invoice_number: str, paid_date: str | None = None) -> bool:
        inv_no = (invoice_number or "").strip().upper()
        pdate = paid_date or date.today().isoformat()
        with self._connect() as con:
            cur = con.execute(
                "UPDATE invoices SET paid=1, paid_at=?, updated_at=? WHERE invoice_number=?",
                (pdate, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), inv_no),
            )
            return cur.rowcount > 0

    def list_invoices(self, as_of: date | None = None) -> list[dict[str, Any]]:
        ref = as_of or date.today()
        out: list[dict[str, Any]] = []
        with self._connect() as con:
            rows = con.execute("SELECT * FROM invoices ORDER BY paid ASC, due_date ASC").fetchall()
        for r in rows:
            item = dict(r)
            due_d = datetime.strptime(item["due_date"], "%Y-%m-%d").date()
            if item["paid"]:
                item["status"] = "paid"
                item["days_overdue"] = 0
            else:
                delta = (ref - due_d).days
                item["days_overdue"] = max(0, delta)
                item["status"] = "overdue" if delta > 0 else "pending"
            out.append(item)
        return out

    def summary_by_currency(self, as_of: date | None = None) -> dict[str, dict[str, float]]:
        summary: dict[str, dict[str, float]] = {}
        for inv in self.list_invoices(as_of=as_of):
            cur = inv["currency"]
            bucket = summary.setdefault(cur, {"paid": 0.0, "pending": 0.0, "overdue": 0.0, "total_unpaid": 0.0})
            amt = float(inv["amount"])
            bucket[inv["status"]] = round(bucket[inv["status"]] + amt, 2)
            if inv["status"] != "paid":
                bucket["total_unpaid"] = round(bucket["total_unpaid"] + amt, 2)
        return summary

    def export_csv(self, out_path: str | Path, as_of: date | None = None) -> Path:
        dest = Path(out_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        rows = self.list_invoices(as_of=as_of)
        cols = [
            "invoice_number", "counterparty", "issue_date", "due_date",
            "amount", "currency", "status", "days_overdue", "email", "payment_ref", "paid_at", "source_file",
        ]
        # UTF-8 BOM makes Excel open Turkish characters cleanly
        with dest.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        return dest

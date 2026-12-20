import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from invoice_chaser.chaser import draft_followup, export_drafts
from invoice_chaser.cli import main as cli_main
from invoice_chaser.ledger import InvoiceLedger
from invoice_chaser.parser import extract_text, parse_invoice_text, scan_folder, suggest_filename


def _write_minimal_pdf(path: Path, lines: list[str]) -> None:
    """Create a valid minimal PDF 1.4 containing plain ASCII text lines."""
    stream_parts = ["BT", "/F1 12 Tf", "50 750 Td", "16 TL"]
    for i, ln in enumerate(lines):
        esc = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream_parts.append(f"({esc}) Tj" if i == 0 else f"T* ({esc}) Tj")
    stream_parts.append("ET")
    stream = "\n".join(stream_parts).encode("latin-1")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("ascii") + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    path.write_bytes(bytes(out))


class ParserTests(unittest.TestCase):
    def test_parse_english_invoice_and_net30(self):
        txt = (
            "Invoice No: INV-2026-042\n"
            "Bill To: Acme Corp\n"
            "Invoice Date: 2026-11-01\n"
            "Terms: Net 30\n"
            "Contact: billing@acme.com\n"
            "Total Due: $1,250.00\n"
        )
        inv = parse_invoice_text(txt, "scan1.txt")
        self.assertEqual(inv["invoice_number"], "INV-2026-042")
        self.assertEqual(inv["counterparty"], "Acme Corp")
        self.assertEqual(inv["issue_date"], "2026-11-01")
        self.assertEqual(inv["due_date"], "2026-12-01")
        self.assertEqual(inv["amount"], 1250.0)
        self.assertEqual(inv["currency"], "USD")
        self.assertEqual(inv["email"], "billing@acme.com")
        self.assertEqual(
            suggest_filename(inv, ".pdf"),
            "2026-11-01_Acme-Corp_INV-2026-042_USD-1250.00.pdf",
        )

    def test_parse_turkish_invoice_with_iban(self):
        txt = (
            "Fatura No: FTR-2026-109\n"
            "Müşteri: Kaya Mimarlik\n"
            "Fatura Tarihi: 01.12.2026\n"
            "Son Ödeme Tarihi: 15.12.2026\n"
            "IBAN: TR12 0006 2000 0000 0001 2345 67\n"
            "Genel Toplam: 12.500,50 TL\n"
            "muhasebe@kaya.com.tr\n"
        )
        inv = parse_invoice_text(txt, "doc.pdf")
        self.assertEqual(inv["invoice_number"], "FTR-2026-109")
        self.assertEqual(inv["amount"], 12500.5)
        self.assertEqual(inv["currency"], "TRY")
        self.assertEqual(inv["due_date"], "2026-12-15")
        self.assertTrue(inv["payment_ref"].startswith("TR12"))

    def test_real_pdf_extraction_and_rename(self):
        with tempfile.TemporaryDirectory() as td:
            pdf = Path(td) / "messy_scan_final.pdf"
            _write_minimal_pdf(
                pdf,
                [
                    "Invoice No: INV-2026-777",
                    "Bill To: Northwind Studio",
                    "Invoice Date: 2026-11-15",
                    "Due Date: 2026-11-30",
                    "Total Due: $850.00",
                    "accounts@northwind.example",
                ],
            )
            txt = extract_text(pdf)
            self.assertIn("INV-2026-777", txt)
            items = scan_folder(Path(td), rename=True, dry_run=False)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["renamed_to"], "2026-11-15_Northwind-Studio_INV-2026-777_USD-850.00.pdf")
            self.assertTrue((Path(td) / items[0]["renamed_to"]).is_file())


class LedgerAndChaserTests(unittest.TestCase):
    def test_ledger_aging_csv_and_drafts(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "test.sqlite"
            led = InvoiceLedger(db_path)
            led.upsert_invoice({
                "invoice_number": "INV-1", "counterparty": "Alpha Co",
                "issue_date": "2026-11-01", "due_date": "2026-11-15",
                "amount": 500.0, "currency": "USD", "email": "ap@alpha.io",
            })
            led.upsert_invoice({
                "invoice_number": "INV-2", "counterparty": "Beta Ltd",
                "issue_date": "2026-12-01", "due_date": "2026-12-10",
                "amount": 1000.0, "currency": "EUR", "email": "ap@beta.io",
            })
            rows = led.list_invoices(as_of=date(2026, 12, 15))
            by_no = {r["invoice_number"]: r for r in rows}
            self.assertEqual(by_no["INV-1"]["status"], "overdue")
            self.assertEqual(by_no["INV-1"]["days_overdue"], 30)
            self.assertEqual(by_no["INV-2"]["days_overdue"], 5)

            self.assertEqual(draft_followup(by_no["INV-1"], "en")["tier"], "final")
            self.assertEqual(draft_followup(by_no["INV-2"], "tr")["tier"], "friendly")

            eml_files = export_drafts(rows, Path(td) / "drafts", lang="en")
            self.assertEqual(len(eml_files), 3)  # 2 eml + summary md
            self.assertTrue(led.mark_paid("INV-1"))
            self.assertEqual(led.summary_by_currency(as_of=date(2026, 12, 15))["USD"]["overdue"], 0.0)

            csv_p = led.export_csv(Path(td) / "out.csv", as_of=date(2026, 12, 15))
            self.assertIn("INV-2", csv_p.read_text(encoding="utf-8-sig"))

    def test_cli_scan_and_paid(self):
        with tempfile.TemporaryDirectory() as td:
            fdir = Path(td) / "invs"
            fdir.mkdir()
            (fdir / "inv.txt").write_text("Invoice No: INV-9\nBill To: Demo\nDue Date: 2026-12-01\nTotal Due: $200.00\n", encoding="utf-8")
            db = Path(td) / "cli.sqlite"
            self.assertEqual(cli_main(["scan", str(fdir), "--db", str(db), "--json"]), 0)
            self.assertEqual(cli_main(["chase", "--db", str(db), "--out", str(Path(td) / "d"), "--lang", "tr"]), 0)
            self.assertEqual(cli_main(["paid", "INV-9", "--db", str(db)]), 0)


if __name__ == "__main__":
    unittest.main()

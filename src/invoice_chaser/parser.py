"""Offline invoice text & PDF extraction, regex parsing, and accountant-ready file renaming."""
from __future__ import annotations

import re
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

_MONTHS = {
    "jan": 1, "january": 1, "ocak": 1,
    "feb": 2, "february": 2, "şubat": 2, "subat": 2,
    "mar": 3, "march": 3, "mart": 3,
    "apr": 4, "april": 4, "nisan": 4,
    "may": 5, "mayıs": 5, "mayis": 5,
    "jun": 6, "june": 6, "haziran": 6,
    "jul": 7, "july": 7, "temmuz": 7,
    "aug": 8, "august": 8, "ağustos": 8, "agustos": 8,
    "sep": 9, "sept": 9, "september": 9, "eylül": 9, "eylul": 9,
    "oct": 10, "october": 10, "ekim": 10,
    "nov": 11, "november": 11, "kasım": 11, "kasim": 11,
    "dec": 12, "december": 12, "aralık": 12, "aralik": 12,
}


def extract_text(path: Path) -> str:
    """Extract UTF-8 text from .pdf (via pdftotext -layout) or plain text files."""
    p = Path(path)
    if p.suffix.lower() == ".pdf":
        proc = subprocess.run(
            ["/usr/bin/pdftotext", "-layout", str(p), "-"],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=20,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"pdftotext failed on {p.name}: {(proc.stderr or '').strip()[:160]}")
        return proc.stdout or ""
    return p.read_text(encoding="utf-8", errors="replace")


def _parse_date_str(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    # YYYY-MM-DD
    m = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            pass
    # DD.MM.YYYY or DD/MM/YYYY
    m = re.search(r"\b(\d{1,2})[./](\d{1,2})[./](20\d{2})\b", s)
    if m:
        d_i, mo_i, y_i = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if mo_i > 12 and d_i <= 12:
            d_i, mo_i = mo_i, d_i
        try:
            return date(y_i, mo_i, d_i).isoformat()
        except ValueError:
            pass
    # Month DD, YYYY
    m = re.search(r"\b([A-Za-zÇĞİÖŞÜçğıöşü]+)\s+(\d{1,2}),?\s+(20\d{2})\b", s)
    if m and m.group(1).lower() in _MONTHS:
        try:
            return date(int(m.group(3)), _MONTHS[m.group(1).lower()], int(m.group(2))).isoformat()
        except ValueError:
            pass
    # DD Month YYYY
    m = re.search(r"\b(\d{1,2})\s+([A-Za-zÇĞİÖŞÜçğıöşü]+)\s+(20\d{2})\b", s)
    if m and m.group(2).lower() in _MONTHS:
        try:
            return date(int(m.group(3)), _MONTHS[m.group(2).lower()], int(m.group(1))).isoformat()
        except ValueError:
            pass
    return ""


def _parse_money(raw: str) -> float:
    s = re.sub(r"[^0-9.,]", "", (raw or "").strip())
    if not s:
        return 0.0
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            # Turkish/EU style: 12.500,00
            s = s.replace(".", "").replace(",", ".")
        else:
            # US style: 12,500.00
            s = s.replace(",", "")
    elif "," in s:
        parts = s.split(",")
        if len(parts[-1]) == 2:
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")
    try:
        return round(float(s), 2)
    except ValueError:
        return 0.0


def _detect_currency(text: str) -> str:
    t = text or ""
    if "€" in t or re.search(r"\bEUR\b", t, re.I):
        return "EUR"
    if "£" in t or re.search(r"\bGBP\b", t, re.I):
        return "GBP"
    if "₺" in t or re.search(r"\b(TRY|TL)\b", t):
        return "TRY"
    if "$" in t or re.search(r"\bUSD\b", t, re.I):
        return "USD"
    return "USD"


def _slug_part(text: str, max_len: int = 28) -> str:
    clean = re.sub(r"[^A-Za-z0-9]+", "-", (text or "").strip()).strip("-")
    return clean[:max_len] or "Unknown"


def parse_invoice_text(text: str, filename: str = "") -> dict[str, Any]:
    """Parse structured invoice metadata from raw invoice text."""
    body = text or ""

    # Invoice number
    inv_no = ""
    for pat in (
        r"(?:Invoice\s*(?:No|Number|#)|Fatura\s*(?:No|Numarası)|INV\s*#?)\s*[:#]?\s*([A-Z0-9][A-Z0-9\-/]{1,24})",
        r"\b(INV[-_/]?\d{2,4}[-_/]?\d{2,6})\b",
        r"\b([A-Z]{2,5}-\d{4}-\d{2,5})\b",
    ):
        m = re.search(pat, body, re.I)
        if m:
            inv_no = m.group(1).strip().upper()
            break
    if not inv_no:
        inv_no = _slug_part(Path(filename).stem if filename else "INV-000", 16).upper()

    # Counterparty (Client / Bill To / Vendor / Sayın)
    counterparty = ""
    for pat in (
        r"(?:Bill\s*To|Client|Customer|Vendor|From|Sayın|Müşteri)\s*:\s*([^\n]+)",
        r"(?:Bill\s*To|Client|Müşteri)\s*\n\s*([^\n]+)",
    ):
        m = re.search(pat, body, re.I)
        if m:
            cand = m.group(1).strip().split("  ")[0].strip(" ,;:")
            if 2 <= len(cand) <= 60:
                counterparty = cand
                break
    if not counterparty:
        for ln in body.splitlines():
            s = ln.strip()
            if s and not re.search(r"^(invoice|fatura|date|total|amount|bill)", s, re.I) and len(s) <= 50:
                counterparty = s
                break
    counterparty = counterparty or "Unknown Client"

    # Dates (issue & due, plus Net N fallback)
    issue_date = ""
    due_date = ""
    m_iss = re.search(r"(?:Invoice\s*Date|Issue\s*Date|Tarih|Fatura\s*Tarihi)\s*:\s*([^\n]+)", body, re.I)
    if m_iss:
        issue_date = _parse_date_str(m_iss.group(1))
    if not issue_date:
        m_any = re.search(r"\b(20\d{2}-\d{2}-\d{2}|\d{2}[./]\d{2}[./]20\d{2})\b", body)
        if m_any:
            issue_date = _parse_date_str(m_any.group(1))
    if not issue_date:
        issue_date = date.today().isoformat()

    m_due = re.search(r"(?:Due\s*Date|Payment\s*Due|Son\s*Ödeme(?:\s*Tarihi)?|Vade(?:\s*Tarihi)?)\s*:\s*([^\n]+)", body, re.I)
    if m_due:
        due_date = _parse_date_str(m_due.group(1))
    if not due_date:
        m_net = re.search(r"\bNet\s*(\d{1,3})\b", body, re.I)
        if m_net:
            base = datetime.strptime(issue_date, "%Y-%m-%d").date()
            due_date = (base + timedelta(days=int(m_net.group(1)))).isoformat()
        else:
            due_date = issue_date

    # Amount & currency
    amount = 0.0
    currency = _detect_currency(body)
    for pat in (
        r"(?:Total\s*Due|Amount\s*Due|Grand\s*Total|Genel\s*Toplam|Ödenecek\s*Tutar|Toplam\s*Tutar|Total)\s*[:\-]?\s*([\$€£₺]?\s*[0-9][0-9.,]*\s*(?:TL|TRY|USD|EUR|GBP)?)",
    ):
        matches = list(re.finditer(pat, body, re.I))
        if matches:
            raw_amt = matches[-1].group(1)
            val = _parse_money(raw_amt)
            if val > 0:
                amount = val
                cur_hit = _detect_currency(raw_amt)
                if cur_hit and any(sym in raw_amt.upper() for sym in ("$", "€", "£", "₺", "TL", "TRY", "USD", "EUR", "GBP")):
                    currency = cur_hit
                break

    # Email & Payment ref (IBAN / ACH)
    m_em = re.search(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b", body)
    email = m_em.group(0) if m_em else ""

    m_iban = re.search(r"\b([A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7})\b", body)
    payment_ref = m_iban.group(1).strip() if m_iban else ""

    return {
        "invoice_number": inv_no,
        "counterparty": counterparty,
        "issue_date": issue_date,
        "due_date": due_date,
        "amount": amount,
        "currency": currency,
        "email": email,
        "payment_ref": payment_ref,
        "source_file": filename,
    }


def suggest_filename(inv: dict[str, Any], ext: str = ".pdf") -> str:
    """Return accountant-ready filename: YYYY-MM-DD_Client_INV-NO_CUR-AMOUNT.ext."""
    dt = inv.get("issue_date") or date.today().isoformat()
    client = _slug_part(str(inv.get("counterparty") or "Client"), 24)
    inv_no = _slug_part(str(inv.get("invoice_number") or "INV"), 20)
    cur = str(inv.get("currency") or "USD").upper()
    amt = f"{float(inv.get('amount') or 0.0):.2f}"
    suffix = ext if ext.startswith(".") else f".{ext}"
    return f"{dt}_{client}_{inv_no}_{cur}-{amt}{suffix}"


def scan_folder(folder: Path, rename: bool = False, dry_run: bool = True) -> list[dict[str, Any]]:
    """Scan all .pdf and .txt invoices in a folder and optionally rename them safely."""
    root = Path(folder)
    if not root.is_dir():
        raise FileNotFoundError(f"Folder not found: {root}")
    results: list[dict[str, Any]] = []
    for p in sorted(root.iterdir()):
        if not p.is_file() or p.suffix.lower() not in (".pdf", ".txt"):
            continue
        txt = extract_text(p)
        inv = parse_invoice_text(txt, filename=p.name)
        suggested = suggest_filename(inv, ext=p.suffix.lower())
        inv["suggested_filename"] = suggested
        inv["renamed_to"] = ""
        if rename and not dry_run and suggested != p.name:
            dest = p.parent / suggested
            idx = 2
            while dest.exists():
                dest = p.parent / f"{Path(suggested).stem}_{idx}{p.suffix.lower()}"
                idx += 1
            p.rename(dest)
            inv["renamed_to"] = dest.name
            inv["source_file"] = dest.name
        results.append(inv)
    return results

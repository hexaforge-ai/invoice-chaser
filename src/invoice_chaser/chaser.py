"""Human-gated follow-up email draft generator ('drafts, not sends') in EN and TR."""
from __future__ import annotations

from email.message import EmailMessage
from pathlib import Path
from typing import Any


def escalation_tier(days_overdue: int) -> str:
    if days_overdue <= 0:
        return "reminder"
    if days_overdue <= 7:
        return "friendly"
    if days_overdue <= 21:
        return "firm"
    return "final"


def draft_followup(inv: dict[str, Any], lang: str = "en", sender_name: str = "HexaForge Studio") -> dict[str, Any]:
    """Generate a ready-to-review follow-up email draft without ever sending automatically."""
    days = int(inv.get("days_overdue") or 0)
    tier = escalation_tier(days)
    inv_no = str(inv.get("invoice_number") or "INV")
    client = str(inv.get("counterparty") or "there")
    amt = f"{float(inv.get('amount') or 0.0):,.2f} {inv.get('currency') or 'USD'}"
    due = str(inv.get("due_date") or "")
    ref = str(inv.get("payment_ref") or "").strip()
    ref_line_en = f"\nPayment Reference / IBAN: {ref}\n" if ref else "\n"
    ref_line_tr = f"\nÖdeme Referansı / IBAN: {ref}\n" if ref else "\n"

    if (lang or "en").lower() == "tr":
        if tier == "reminder":
            subj = f"Hatırlatma: {inv_no} numaralı fatura (vade: {due})"
            body = (
                f"Merhaba {client},\n\n"
                f"{inv_no} numaralı ve {amt} tutarındaki faturanın son ödeme tarihi {due} olarak yaklaşmaktadır.\n"
                f"Planlamanız için kısaca hatırlatmak istedim.{ref_line_tr}\n"
                f"Teşekkürler,\n{sender_name}\n"
            )
        elif tier == "friendly":
            subj = f"Nazik Hatırlatma: {inv_no} faturası ({days} gün gecikti)"
            body = (
                f"Merhaba {client},\n\n"
                f"{due} vadeli {inv_no} numaralı ({amt}) faturanın ödemesi {days} gün gecikmiş görünüyor.\n"
                f"Ödemeyi yaptıysanız lütfen bu e-postayı dikkate almayın ve dekont paylaşın.{ref_line_tr}\n"
                f"İyi çalışmalar,\n{sender_name}\n"
            )
        elif tier == "firm":
            subj = f"Ödeme Takibi: {inv_no} — {days} gün gecikmiş ({amt})"
            body = (
                f"Merhaba {client},\n\n"
                f"{inv_no} numaralı ve {amt} tutarındaki fatura ({due} vadeli) şu an {days} gündür ödenmemiştir.\n"
                f"Ödeme planınızı ve net transfer tarihini bugün paylaşabilir misiniz?{ref_line_tr}\n"
                f"Saygılarımla,\n{sender_name}\n"
            )
        else:
            subj = f"Son Hatırlatma: {inv_no} — {days} gün gecikmiş ({amt})"
            body = (
                f"Merhaba {client},\n\n"
                f"{inv_no} numaralı {amt} tutarındaki fatura {days} gündür (vade: {due}) açık durumdadır.\n"
                f"Süreci resmi takibe almadan önce 48 saat içinde ödeme yapılmasını rica ederiz.{ref_line_tr}\n"
                f"Saygılarımla,\n{sender_name}\n"
            )
    else:
        if tier == "reminder":
            subj = f"Upcoming invoice {inv_no} (due {due})"
            body = (
                f"Hi {client},\n\n"
                f"Just a quick heads-up that invoice {inv_no} for {amt} is due on {due}.\n"
                f"Let me know if you need anything else before processing.{ref_line_en}\n"
                f"Best,\n{sender_name}\n"
            )
        elif tier == "friendly":
            subj = f"Friendly reminder: Invoice {inv_no} ({days} days past due)"
            body = (
                f"Hi {client},\n\n"
                f"Invoice {inv_no} for {amt} (due {due}) is now {days} days past due.\n"
                f"If payment is already on the way, feel free to ignore this note or share the confirmation.{ref_line_en}\n"
                f"Best,\n{sender_name}\n"
            )
        elif tier == "firm":
            subj = f"Payment status: Invoice {inv_no} — {days} days overdue ({amt})"
            body = (
                f"Hi {client},\n\n"
                f"Following up on invoice {inv_no} for {amt}, which was due on {due} ({days} days overdue).\n"
                f"Could you confirm the exact transfer date today so I can update my ledger?{ref_line_en}\n"
                f"Thanks,\n{sender_name}\n"
            )
        else:
            subj = f"Final notice: Invoice {inv_no} — {days} days overdue ({amt})"
            body = (
                f"Hi {client},\n\n"
                f"Invoice {inv_no} for {amt} (due {due}) remains unpaid after {days} days.\n"
                f"Please settle this balance within 48 hours or reply today to confirm a resolution plan.{ref_line_en}\n"
                f"Regards,\n{sender_name}\n"
            )

    return {
        "invoice_number": inv_no,
        "to": str(inv.get("email") or ""),
        "tier": tier,
        "days_overdue": days,
        "subject": subj,
        "body": body,
    }


def export_drafts(invoices: list[dict[str, Any]], out_dir: Path, lang: str = "en", sender_name: str = "HexaForge Studio") -> list[Path]:
    """Write RFC 5322 .eml drafts + DRAFTS-SUMMARY.md for unpaid invoices."""
    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    summary = ["# Follow-Up Drafts (Review Before Sending)", ""]
    for inv in invoices:
        if inv.get("status") == "paid":
            continue
        dr = draft_followup(inv, lang=lang, sender_name=sender_name)
        msg = EmailMessage()
        msg["Subject"] = dr["subject"]
        msg["To"] = dr["to"] or "client@example.com"
        msg["X-Unsent"] = "1"
        msg.set_content(dr["body"])
        eml_path = dest / f"{dr['invoice_number']}_{dr['tier']}.eml"
        eml_path.write_bytes(msg.as_bytes())
        written.append(eml_path)
        summary.append(f"- **{dr['invoice_number']}** (`{dr['tier']}`, {dr['days_overdue']}d) → `{eml_path.name}` — {dr['subject']}")
    md_path = dest / "DRAFTS-SUMMARY.md"
    md_path.write_text("\n".join(summary) + "\n", encoding="utf-8")
    written.append(md_path)
    return written

"""Zero-dependency local Web UI for invoice-chaser (127.0.0.1 only)."""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .chaser import draft_followup
from .ledger import InvoiceLedger
from .parser import parse_invoice_text

_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Invoice Chaser — HexaForge</title>
<style>
body{margin:0;font-family:system-ui,-apple-system,sans-serif;background:#0B1220;color:#F8FAFC;padding:28px}
.wrap{max-width:980px;margin:0 auto}h1{margin:0 0 6px;font-size:26px}.sub{color:#94A3B8;margin:0 0 20px;font-size:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-bottom:20px}
.card{background:#111C33;border:1px solid #1E293B;border-radius:12px;padding:16px}
textarea,input,select{width:100%;box-sizing:border-box;background:#0B1220;color:#F8FAFC;border:1px solid #334155;border-radius:8px;padding:10px;font-family:inherit}
button{background:#38BDF8;color:#0B1220;border:0;border-radius:8px;padding:9px 14px;font-weight:700;cursor:pointer;margin-right:6px}
button.sec{background:#1E293B;color:#E2E8F0}table{width:100%;border-collapse:collapse;font-size:13px;margin-top:12px}
th,td{padding:8px;border-bottom:1px solid #1E293B;text-align:left}.overdue{color:#F87171;font-weight:700}.pending{color:#FBBF24}.paid{color:#34D399}
pre{background:#0B1220;border:1px solid #1E293B;border-radius:8px;padding:12px;white-space:pre-wrap;font-size:12px}
</style></head><body><div class="wrap">
<h1>Invoice Chaser <span style="color:#38BDF8;font-size:14px">v0.1.0 · Offline-First</span></h1>
<p class="sub">Zero-cloud invoice parser, overdue tracker &amp; human-approved follow-up drafter ("drafts, not sends").</p>
<div class="grid" id="summary"></div>
<div class="card"><h3>Parse &amp; Add Invoice Text</h3>
<textarea id="raw" rows="5" placeholder="Paste invoice text (e.g. Invoice No: INV-2026-014, Client: Acme Corp, Due Date: 2026-12-01, Total Due: $1,250.00, billing@acme.com)"></textarea>
<div style="margin-top:10px"><button onclick="addInv()">Parse &amp; Save</button><select id="lang" style="width:90px;display:inline-block"><option value="en">EN</option><option value="tr">TR</option></select></div></div>
<div class="card" style="margin-top:16px"><h3>Receivables Ledger</h3><table id="tbl"><thead><tr><th>Invoice</th><th>Client</th><th>Amount</th><th>Due</th><th>Status</th><th>Actions</th></tr></thead><tbody></tbody></table></div>
<div class="card" style="margin-top:16px"><h3>Follow-Up Draft Preview</h3><pre id="draft">Click "Draft" on any unpaid invoice to generate a ready-to-review follow-up email.</pre></div>
</div><script>
async function load(){
  const r=await (await fetch('/api/invoices')).json();
  document.getElementById('summary').innerHTML=Object.entries(r.summary||{}).map(([c,v])=>`<div class="card"><div style="color:#94A3B8;font-size:12px">${c} UNPAID</div><div style="font-size:22px;font-weight:700">${v.total_unpaid.toFixed(2)}</div><div style="font-size:12px;color:#F87171">Overdue: ${v.overdue.toFixed(2)}</div></div>`).join('')||'<div class="card">No invoices yet.</div>';
  document.querySelector('#tbl tbody').innerHTML=(r.invoices||[]).map(i=>`<tr><td>${i.invoice_number}</td><td>${i.counterparty}</td><td>${Number(i.amount).toFixed(2)} ${i.currency}</td><td>${i.due_date}</td><td class="${i.status}">${i.status}${i.days_overdue?' ('+i.days_overdue+'d)':''}</td><td><button class="sec" onclick="mkDraft('${i.invoice_number}')">Draft</button>${i.status!=='paid'?`<button onclick="markPaid('${i.invoice_number}')">Paid</button>`:''}</td></tr>`).join('');
}
async function addInv(){
  const text=document.getElementById('raw').value.trim();if(!text)return;
  await fetch('/api/parse',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text})});
  document.getElementById('raw').value='';load();
}
async function markPaid(no){await fetch('/api/paid',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({invoice_number:no})});load();}
async function mkDraft(no){const lang=document.getElementById('lang').value;const r=await (await fetch(`/api/draft?invoice_number=${encodeURIComponent(no)}&lang=${lang}`)).json();document.getElementById('draft').textContent=`Subject: ${r.subject}\nTo: ${r.to}\n\n${r.body}`;}
load();
</script></body></html>"""


def serve_web(port: int = 8795, db_path: str | Path = "invoices.sqlite") -> None:
    ledger = InvoiceLedger(db_path)

    class Handler(BaseHTTPRequestHandler):
        def _json(self, payload: Any, code: int = 200) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/":
                raw = _HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            if self.path.startswith("/api/invoices"):
                self._json({"invoices": ledger.list_invoices(), "summary": ledger.summary_by_currency()})
                return
            if self.path.startswith("/api/draft"):
                from urllib.parse import parse_qs, urlparse
                qs = parse_qs(urlparse(self.path).query)
                no = (qs.get("invoice_number") or [""])[0].upper()
                lang = (qs.get("lang") or ["en"])[0]
                inv = next((x for x in ledger.list_invoices() if x["invoice_number"] == no), None)
                if not inv:
                    self._json({"error": "Not found"}, 404)
                    return
                self._json(draft_followup(inv, lang=lang))
                return
            self._json({"error": "Not found"}, 404)

        def do_POST(self) -> None:  # noqa: N802
            ln = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(ln).decode("utf-8") or "{}") if ln else {}
            if self.path == "/api/parse":
                inv = parse_invoice_text(str(body.get("text") or ""), filename="web_paste.txt")
                ledger.upsert_invoice(inv)
                self._json({"ok": True, "invoice": inv})
                return
            if self.path == "/api/paid":
                ok = ledger.mark_paid(str(body.get("invoice_number") or ""))
                self._json({"ok": ok}, 200 if ok else 404)
                return
            self._json({"error": "Not found"}, 404)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    print(f"Invoice Chaser Web UI running on http://127.0.0.1:{port}/ (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()

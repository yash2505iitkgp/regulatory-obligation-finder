"""Exports (FR-26, FR-29) and the HTML results screen (section 9 layout order)."""
from __future__ import annotations
import datetime as dt, html, hashlib
from pathlib import Path

HEAD = ["Obligation", "Scope / filer", "Category", "Status", "Reason", "Due date / deadline", "Frequency", "States", "Recipient", "Format / channel", "Owner", "Citation", "Confidence / verify", "Size trigger", "KB last verified", "Prep class"]
def _row(r):
    st = ", ".join(f"{s['state']}{'*' if s['status'] != 'certain' else ''}" for s in r["states"] if s["status"] not in ("dropped",)) or ""
    size = ""
    if r["size_triggered"] and r["size_trigger"]:
        t = r["size_trigger"]; size = f"{t['level']} >= ${t['threshold_usd']:,} (basis FY{r['basis_year']}; {t['premium_definition']})"
    ver = r["confidence"] + ((" - " + " | ".join(r["verify_tags"])) if r["verify_tags"] else "") + (" | STALE" if r["stale"] else "")
    return [r["name"], r["scope_name"], r["category"], r["status"], r["reason"], r["due_text"] or "", r["frequency"], st, r["recipient"], r["channel"], r["owner"], r["citation"], ver, size, r["last_verified"], r["prep_class"]]

def _sorted_dated(rows):
    return sorted(rows, key=lambda r: (r["occurrences"][0]["date"] if r["occurrences"] else "9999", r["id"]))

def split_sections(res):
    rows = res["rows"]
    return {"size": [r for r in rows if r["size_triggered"]],
            "calendar": [r for r in rows if r["kind"] == "recurring"],
            "ongoing": [r for r in rows if r["kind"] == "ongoing"],
            "event": [r for r in rows if r["kind"] == "event"]}

# ------------------------------------------------------------------ XLSX
def export_xlsx(res, profile, path):
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill
    wb = Workbook(); disc = res["disclaimer"]
    def sheet(title, header, rows, first=False, widths=None):
        ws = wb.active if first else wb.create_sheet(); ws.title = title[:31]
        ws.append([disc]); ws["A1"].font = Font(italic=True, size=9); ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(6, len(header)))
        ws["A1"].alignment = Alignment(wrap_text=True, vertical="top"); ws.row_dimensions[1].height = 48
        ws.append(header)
        for c in ws[2]: c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F3A5F"); c.alignment = Alignment(wrap_text=True, vertical="top")
        for r in rows: ws.append(r)
        for row in ws.iter_rows(min_row=3):
            for c in row: c.alignment = Alignment(wrap_text=True, vertical="top")
        for i, h in enumerate(header):
            ws.column_dimensions[chr(65 + i) if i < 26 else "A"].width = (widths or {}).get(i, 24 if i not in (4, 11, 12) else 48)
        ws.freeze_panes = "A3"; ws.auto_filter.ref = f"A2:{chr(64 + len(header))}{max(2, ws.max_row)}"; return ws
    s = res["summary"]; sm = [["Run ID", res["run"]["run_id"]], ["Reporting year", res["run"]["reporting_year"]], ["Profile", f"{res['run']['profile_id']} v{res['run']['profile_version']}"], ["KB", f"{res['run']['kb_version']} ({res['run']['kb_status']})"],
          ["As-of date", s["as_of"]], ["Obligations found", s["obligations_found"]], ["Size-triggered", s["size_triggered"]], ["Event-driven", s["event_driven"]], ["Items needing review", s["needs_review"]],
          ["Insufficient information", s["insufficient_information"]], ["Next deadline", f"{s['next_deadline']['date']} - {s['next_deadline']['obligation']} ({s['next_deadline']['owner']})" if s["next_deadline"] else "none"], ["Results hash", res["results_hash"]], ["Notice", res["ai_notice"]]]
    sheet("Summary", ["Item", "Value"], sm, first=True, widths={0: 28, 1: 90})
    sheet("Review flags", ["Severity", "Type", "Code", "Status", "Text", "Question"], [[f["severity"], f["type"], f["code"], f["status"], f["text"], f["question"] or ""] for f in res["review_flags"]], widths={4: 90, 5: 50})
    sec = split_sections(res)
    sheet("Calendar (all)", HEAD, [_row(r) for r in _sorted_dated(res["rows"])])
    sheet("Size-triggered", HEAD, [_row(r) for r in _sorted_dated(sec["size"])])
    sheet("Recurring calendar", HEAD + ["Dates"], [_row(r) + [", ".join(o["date"] for o in r["occurrences"])] for r in _sorted_dated(sec["calendar"])])
    sheet("Ongoing line-specific", HEAD, [_row(r) for r in sec["ongoing"]])
    sheet("Event-driven", ["Obligation", "Scope / filer", "Status", "Trigger", "Deadline", "Recipient", "Owner", "Citation", "Confidence / verify", "Reason"],
          [[r["name"], r["scope_name"], r["status"], r["trigger"], r["deadline"], r["recipient"], r["owner"], r["citation"], r["confidence"], r["reason"]] for r in sec["event"]])
    sheet("Not applicable", ["Obligation", "Scope / filer", "Reason", "Citation"], [[r["name"], r["scope_name"], r["reason"], r["citation"]] for r in res["not_applicable"]])
    sheet("Coverage scope", ["Area", "Assessed?", "Detail"], [[c["category"], "Assessed", f"{c['kb_entries']} KB entries"] for c in res["coverage"]["assessed"]] + [[c["area"], "NOT assessed", c["reason"]] for c in res["coverage"]["not_assessed"]], widths={0: 50, 2: 70})
    if profile:
        sheet("Input profile", ["Field", "Value", "Status", "Sources (provenance)"], [[k, str(v["value"]), v["status"], "; ".join(f"{p['source_document']} [{p['locator']}] via {p['method']}" for p in v["provenance"])] for k, v in sorted(profile["fields"].items())], widths={1: 40, 3: 90})
    sheet("Disclaimer", ["Disclaimer"], [[disc]], widths={0: 140})
    Path(path).parent.mkdir(parents=True, exist_ok=True); wb.save(path)

# ------------------------------------------------------------------ ICS
def _esc(t): return str(t).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
def _fold(line):
    out = []; b = line.encode("utf-8")
    while len(b) > 74:
        cut = 74
        while cut > 0 and (b[cut] & 0xC0) == 0x80: cut -= 1
        out.append(b[:cut].decode("utf-8")); b = b[cut:]; line = " " + b.decode("utf-8"); b = line.encode("utf-8")
    out.append(b.decode("utf-8")); return "\r\n".join(out)

def export_ics(res, path):
    stamp = res["run"]["as_of"].replace("-", "") + "T000000Z"
    L = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Regulatory Obligation Finder//EN", "CALSCALE:GREGORIAN", "X-WR-CALNAME:Regulatory obligations " + str(res["run"]["reporting_year"]),
         "X-WR-CALDESC:" + _esc(f"Run {res['run']['run_id']} | KB {res['run']['kb_version']} ({res['run']['kb_status']}) | as of {res['run']['as_of']} | " + res["disclaimer"]), "X-ROF-RUN-ID:" + res["run"]["run_id"]]
    for r in res["rows"]:
        desc = f"Status: {r['status']}\nOwner: {r['owner']} ({r['owner_role']})\nRecipient: {r['recipient']}\nChannel: {r['channel']}\nCitation: {r['citation']}\nConfidence: {r['confidence']}" + \
               ("\nVerify: " + " | ".join(r["verify_tags"]) if r["verify_tags"] else "") + f"\nReason: {r['reason']}\nPrep class: {r['prep_class']}\n\n{res['disclaimer']}"
        uid0 = hashlib.sha256(f"{r['id']}|{r['scope_id']}|{res['run']['reporting_year']}".encode()).hexdigest()[:20]
        if r["occurrences"]:
            for i, o in enumerate(r["occurrences"]):
                d = o["date"].replace("-", ""); nxt = (dt.date.fromisoformat(o["date"]) + dt.timedelta(days=1)).strftime("%Y%m%d")
                L += ["BEGIN:VEVENT", f"UID:{uid0}-{i}@rof.example", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{d}", f"DTEND;VALUE=DATE:{nxt}", "SUMMARY:" + _esc(f"{r['name']} [{r['status']}]" + (" (verify)" if r["verify_tags"] else "")),
                      "DESCRIPTION:" + _esc(desc + ("\n" + o["note"] if o["note"] else "")), "CATEGORIES:" + _esc(r["category"]), "STATUS:TENTATIVE" if r["status"] != "Applies" else "STATUS:CONFIRMED"]
                for off in res["reminder_offsets_days"]:
                    L += ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + _esc(f"{r['name']} due in {off} days"), f"TRIGGER:-P{off}D", "END:VALARM"]
                L.append("END:VEVENT")
        else:
            L += ["BEGIN:VTODO", f"UID:{uid0}-t@rof.example", f"DTSTAMP:{stamp}", "SUMMARY:" + _esc(f"{r['name']} [{r['status']}] - {r['kind']}"), "DESCRIPTION:" + _esc(f"Timing: {r['due_text']}\n" + desc), "CATEGORIES:" + _esc(r["category"]), "STATUS:NEEDS-ACTION", "END:VTODO"]
    L.append("END:VCALENDAR")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("\r\n".join(_fold(x) for x in L) + "\r\n", encoding="utf-8", newline="")

# ------------------------------------------------------------------ PDF
def export_pdf(res, profile, path):
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
    ss = getSampleStyleSheet(); sm = ParagraphStyle("sm", parent=ss["BodyText"], fontSize=6.5, leading=8); hd = ParagraphStyle("hd", parent=sm, textColor=colors.white, fontName="Helvetica-Bold")
    P = lambda t, st=sm: Paragraph(html.escape(str(t)).replace("\n", "<br/>"), st)
    def footer(c, d):
        c.saveState(); c.setFont("Helvetica", 6.5); c.drawString(30, 18, res["disclaimer"][:210]); c.drawString(30, 10, res["disclaimer"][210:420]); c.drawRightString(762, 10, f"Page {d.page}"); c.restoreState()
    doc = SimpleDocTemplate(str(path), pagesize=landscape(letter), leftMargin=30, rightMargin=30, topMargin=30, bottomMargin=36, title="Regulatory obligations " + str(res["run"]["reporting_year"]))
    st = []; s = res["summary"]
    st += [Paragraph(f"Regulatory Obligation Finder - {res['run']['reporting_year']} calendar", ss["Title"]), P(res["ai_notice"], ss["BodyText"]), Spacer(1, 6),
           P(f"Obligations found: {s['obligations_found']} | Size-triggered: {s['size_triggered']} | Event-driven: {s['event_driven']} | Needing review: {s['needs_review']} | Next deadline: " + (f"{s['next_deadline']['date']} {s['next_deadline']['obligation']}" if s["next_deadline"] else "none"), ss["BodyText"]),
           P(f"Run {res['run']['run_id']} | Profile {res['run']['profile_id']} v{res['run']['profile_version']} | KB {res['run']['kb_version']} ({res['run']['kb_status']}) | as of {s['as_of']}", ss["BodyText"]), Spacer(1, 8), Paragraph("Review flags", ss["Heading2"])]
    t = Table([[P("Severity", hd), P("Code", hd), P("Flag", hd)]] + [[P(f["severity"]), P(f["code"]), P(f["text"])] for f in res["review_flags"]], colWidths=[50, 80, 600], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")), ("GRID", (0, 0), (-1, -1), .25, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")])); st += [t, PageBreak()]
    def tbl(title, rows):
        st.append(Paragraph(title, ss["Heading2"]))
        data = [[P(h, hd) for h in ("Due / deadline", "Obligation", "Scope", "Status", "Owner", "Recipient / channel", "Citation", "Confidence / verify")]]
        for r in rows:
            data.append([P(r["due_text"] or ""), P(r["name"]), P(r["scope_name"]), P(r["status"]), P(r["owner"]), P(f"{r['recipient']} / {r['channel']}"), P(r["citation"]), P(r["confidence"] + (": " + " | ".join(r["verify_tags"][:2]) if r["verify_tags"] else ""))])
        t = Table(data, colWidths=[75, 120, 70, 55, 55, 110, 120, 125], repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")), ("GRID", (0, 0), (-1, -1), .25, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F2F5F9")])])); st.append(t); st.append(Spacer(1, 8))
    sec = split_sections(res)
    tbl("Size-triggered obligations", sec["size"]); tbl("Recurring calendar", _sorted_dated(sec["calendar"])); tbl("Ongoing, line-specific filings", sec["ongoing"]); tbl("Event-driven obligations", sec["event"])
    st.append(Paragraph("Coverage scope", ss["Heading2"]))
    st.append(P("Assessed: " + ", ".join(f"{c['category']} ({c['kb_entries']})" for c in res["coverage"]["assessed"]), ss["BodyText"]))
    st.append(P("Not assessed: " + "; ".join(c["area"] for c in res["coverage"]["not_assessed"]), ss["BodyText"]))
    st += [Spacer(1, 8), Paragraph("Disclaimer", ss["Heading2"]), P(res["disclaimer"], ss["BodyText"])]
    Path(path).parent.mkdir(parents=True, exist_ok=True); doc.build(st, onFirstPage=footer, onLaterPages=footer)

# ------------------------------------------------------------------ HTML (results screen)
CSS = """:root{--bg:#fff;--fg:#14202e;--mut:#4a5a6a;--line:#c9d3de;--head:#1f3a5f;--hf:#fff;--warn:#8a4b00;--bad:#a01919;--ok:#0b6b3a}
body{font:15px/1.45 system-ui,sans-serif;margin:0;background:var(--bg);color:var(--fg)}main{max-width:1280px;margin:0 auto;padding:16px}
h1{font-size:24px}h2{font-size:19px;border-bottom:2px solid var(--head);padding-bottom:4px;margin-top:28px}table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border:1px solid var(--line);padding:5px 7px;vertical-align:top;text-align:left}th{background:var(--head);color:var(--hf);position:sticky;top:0}th button{all:unset;cursor:pointer;font-weight:bold}
.cards{display:flex;gap:10px;flex-wrap:wrap}.card{border:1px solid var(--line);border-radius:6px;padding:10px 14px;min-width:150px}.card b{font-size:26px;display:block}
.tag{display:inline-block;border:1px solid currentColor;border-radius:10px;padding:0 7px;font-size:12px;margin:1px}.Applies{color:var(--ok)}.Likely{color:var(--warn)}.Insuf{color:var(--bad)}.verify{color:var(--warn)}
.notice{border-left:5px solid var(--warn);padding:8px 12px;background:#fff7e8;margin:12px 0}small,.mut{color:var(--mut)}details summary{cursor:pointer}
@media (prefers-color-scheme:dark){:root{--bg:#10161d;--fg:#e8eef5;--mut:#a9b6c4;--line:#3a4756;--head:#27476f;--warn:#f0b35a;--bad:#ff8a8a;--ok:#6fd49a}.notice{background:#2a2216}}
:focus-visible{outline:3px solid #2a7de1;outline-offset:2px}"""
FILTER_JS = """(function(){const ids=['f-status','f-category','f-owner','f-scope','f-state','f-text'];const g=i=>document.getElementById(i);function apply(){const v={status:g('f-status').value,category:g('f-category').value,owner:g('f-owner').value,scope:g('f-scope').value,state:g('f-state').value,text:g('f-text').value.toLowerCase()};let shown=0,total=0;document.querySelectorAll('table.sortable tbody tr[data-status]').forEach(r=>{const d=r.dataset;const ok=(!v.status||d.status===v.status)&&(!v.category||d.category===v.category)&&(!v.owner||d.owner===v.owner)&&(!v.scope||d.scope===v.scope)&&(!v.state||(' '+d.states+' ').includes(' '+v.state+' '))&&(!v.text||d.text.includes(v.text));r.hidden=!ok;if(!r.classList.contains('detail')){total++;if(ok)shown++}});g('f-count').textContent=shown+' of '+total+' rows shown'}ids.forEach(i=>g(i)&&g(i).addEventListener('input',apply));apply()})();"""
JS = """document.querySelectorAll('table.sortable').forEach(t=>{t.querySelectorAll('th button').forEach((b,i)=>b.addEventListener('click',()=>{const tb=t.tBodies[0];const rows=[...tb.rows].filter(r=>!r.classList.contains('detail'));const dir=b.dataset.d=b.dataset.d==='a'?'d':'a';
rows.sort((x,y)=>{const a=x.cells[i].innerText.trim(),c=y.cells[i].innerText.trim();return (dir==='a'?1:-1)*a.localeCompare(c,undefined,{numeric:true})});rows.forEach(r=>{tb.appendChild(r);const d=r.nextElementSibling;if(d&&d.classList.contains('detail'))tb.appendChild(d)})}))});"""
def e(x): return html.escape(str(x if x is not None else ""))
def cls(s): return "Applies" if s == "Applies" else "Likely" if s.startswith("Likely") else "Insuf" if s.startswith("Insuf") else ""

def _obl_table(rows, cols, tid, cap):
    h = "".join(f"<th scope='col'><button>{e(c[0])}</button></th>" for c in cols)
    body = ""
    for r in rows:
        tds = "".join(f"<td>{c[1](r)}</td>" for c in cols)
        st_codes = " ".join(x["state"] for x in r["states"] if x["status"] != "dropped")
        da = f"data-status='{e(r['status'])}' data-category='{e(r['category'])}' data-owner='{e(r['owner'])}' data-scope='{e(r['scope_name'])}' data-states='{e(st_codes)}' data-text='{e((r['name'] + ' ' + r['id']).lower())}'"
        ev_ = r["evidence"]
        evid = ("<table><caption class='mut'>Decision evidence</caption><tbody>"
                f"<tr><th scope='row'>Rule</th><td>{e(ev_['rule_id'])} v{ev_['rule_version']} · KB {e(ev_['kb_version'])} · review status: <b>{e(ev_['kb_review_status'])}</b> · jurisdiction level: {e(ev_['jurisdiction_level'])}</td></tr>"
                f"<tr><th scope='row'>Inputs</th><td>" + (e('; '.join(f"{i['field']} = {i['value']} ({i['profile_status']})" for i in ev_['inputs'])) or "none") + "</td></tr>"
                f"<tr><th scope='row'>Conditions</th><td>" + (e('; '.join(f"{c['test']} -> {c['result']}" for c in ev_['conditions'])) or "none") + "</td></tr>"
                f"<tr><th scope='row'>Threshold</th><td>{e(ev_['threshold'] or 'n/a')}</td></tr>"
                f"<tr><th scope='row'>Adoption basis</th><td>" + (e('; '.join(f"{a['state']}: {a['status']} (verified={a['verified']}, unverified claim: {a['claimed_unverified']})" for a in ev_['adoption'])) or "n/a") + "</td></tr>"
                f"<tr><th scope='row'>Unknowns</th><td>{e('; '.join(ev_['unknowns']) or 'none')}</td></tr>"
                f"<tr><th scope='row'>Open discrepancies relied on</th><td>{e('; '.join(x['discrepancy'] for x in ev_['unresolved_discrepancies']) or 'none')}</td></tr>"
                f"<tr><th scope='row'>Date derivation</th><td>{e('; '.join((o['basis'] + ' -> ' + o['date'] + (' (rolled per ' + o['rollover_source'] + ')' if o['rolled'] else '')) for o in r['occurrences']) or 'no computed date')}</td></tr></tbody></table>")
        body += f"<tr {da}>{tds}</tr><tr class='detail' {da}><td colspan='{len(cols)}'><details><summary>Rule logic, citation and provenance - {e(r['id'])}</summary><ul>" + "".join(f"<li>{e(t)}</li>" for t in r["rule_trace"]) + \
                f"</ul>{evid}<p><b>Citation:</b> {e(r['citation'])} ({e(r['jurisdiction'])})<br><b>KB last verified:</b> {e(r['last_verified'])} by {e(r['verifier'])}<br><b>Profile fields used:</b> {e(', '.join(r['profile_fields_used']))}" + \
                ("<br><b>States:</b> " + e("; ".join(f"{s['state']} [{s['status']}] {' '.join(s['notes'])}" for s in r['states'])) if r["states"] else "") + "</p></details></td></tr>"
    return f"<table class='sortable' id='{tid}'><caption class='mut'>{e(cap)}</caption><thead><tr>{h}</tr></thead><tbody>{body}</tbody></table>"

def export_html(res, profile, path, discrepancies=None, legacy_cmp=None):
    s = res["summary"]; sec = split_sections(res)
    stat = lambda r: f"<span class='tag {cls(r['status'])}'>{e(r['status'])}</span>"
    ver = lambda r: f"<span class='tag {'verify' if r['verify_tags'] else ''}'>{e(r['confidence'])}</span>" + ("<span class='tag verify'>STALE</span>" if r["stale"] else "") + "".join(f"<br><small>{e(v)}</small>" for v in r["verify_tags"])
    due = lambda r: e(r["due_text"]) + "".join(f"<br><small>{e(o['note'])}</small>" for o in r["occurrences"] if o["note"])
    cols_cal = [("Due", due), ("Obligation", lambda r: e(r["name"])), ("Status", stat), ("Reason", lambda r: e(r.get("reason_plain") or r["reason"]) + (" <small>(AI-phrased; rule text in details)</small>" if r.get("reason_plain") else "")), ("Owner", lambda r: e(r["owner"])), ("Category", lambda r: e(r["category"])),
                ("Recipient / channel", lambda r: e(r["recipient"] + " / " + r["channel"])), ("Confidence", ver), ("Prep", lambda r: e(r["prep_class"]))]
    cols_size = [("Obligation", lambda r: e(r["name"])), ("Status", stat), ("Threshold", lambda r: e(f"{r['size_trigger']['level']} ≥ ${r['size_trigger']['threshold_usd']:,}")), ("Premium basis", lambda r: e(f"FY{r['basis_year']}; {r['size_trigger']['premium_definition']}")),
                 ("Source", lambda r: e(r["citation"])), ("Reason", lambda r: e(r["reason"]))]
    cols_ev = [("Obligation", lambda r: e(r["name"])), ("Status", stat), ("Trigger", lambda r: e(r["trigger"])), ("Deadline", lambda r: e(r["deadline"])), ("Recipient", lambda r: e(r["recipient"])), ("Owner", lambda r: e(r["owner"])), ("Confidence", ver)]
    cols_on = [("Obligation", lambda r: e(r["name"])), ("Status", stat), ("Frequency", lambda r: e(r["frequency"])), ("Owner", lambda r: e(r["owner"])), ("Recipient / channel", lambda r: e(r["recipient"] + " / " + r["channel"])), ("Confidence", ver)]
    out = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Regulatory obligations {res['run']['reporting_year']}</title><style>{CSS}</style></head><body><main>",
           f"<h1>Regulatory Obligation Finder - {res['run']['reporting_year']}</h1><div class='notice' role='note'><b>{e(res['ai_notice'])}</b> KB {e(res['run']['kb_version'])}: {e(res['run']['kb_status'])}. Run <code>{e(res['run']['run_id'])}</code> · as of {e(res['run']['as_of'])}.</div>"]
    # 1 input recap
    out.append("<h2>1. Input recap</h2>")
    if profile:
        out.append("<table><caption class='mut'>Profile with provenance (FR-32)</caption><thead><tr><th>Field</th><th>Value</th><th>Status</th><th>Source</th></tr></thead><tbody>")
        for k, v in sorted(profile["fields"].items()):
            src = "; ".join(f"{p['source_document']} [{p['locator']}] ({p['method']})" for p in v["provenance"]) or "-"
            alt = "".join(f"<br><small>also: {e(a['value'])} - {e(a['source_document'])} ({e(a['precision'])})</small>" for a in v["alternatives"])
            out.append(f"<tr><td>{e(k)}</td><td>{e(v['value'])}{alt}</td><td>{e(v['status'])}</td><td><details><summary>{e(src[:60])}…</summary>{e(src)}</details></td></tr>")
        out.append("</tbody></table><h3>Source documents</h3><ul>" + "".join(f"<li>{e(d['name'])} - {e(d['detected_type'])} - <b>{e(d['usage'])}</b> <small>sha256 {e(d['sha256'][:12])}… as-of {e(d['as_of'])}</small></li>" for d in profile["sources"]) + "</ul>")
        if profile["intake"]["injection_attempts"]: out.append("<div class='notice'>Embedded instructions were ignored and logged: " + e("; ".join(f"{i['document']} line {i['line']}" for i in profile["intake"]["injection_attempts"])) + "</div>")
        out.append("<h3>Discrepancy panel</h3><table><caption class='mut'>Discrepancies with sources and proposed resolutions (FR-33)</caption><thead><tr><th>ID</th><th>Code</th><th>Severity</th><th>Status</th><th>Issue</th><th>Sources</th><th>Proposed</th></tr></thead><tbody>" +
                   "".join(f"<tr><td>{e(d['id'])}</td><td>{e(d['code'])}</td><td>{e(d['severity'])}</td><td>{e(d['status'])}</td><td>{e(d['title'])}<br><small>{e(d['message'])}</small></td><td>{e('; '.join(x['document'] + ' [' + x['locator'] + ']: ' + str(x['value']) for x in d['sources']))}</td><td>{e(d['proposed']['rationale'] + ' -> ' + str(d['proposed']['value']) if d['proposed'] else '')}</td></tr>" for d in profile["discrepancies"]) + "</tbody></table>")
    out.append(f"<h2>2. Summary</h2><div class='cards'><div class='card'><b>{s['obligations_found']}</b>obligations found</div><div class='card'><b>{s['size_triggered']}</b>size-triggered</div><div class='card'><b>{s['event_driven']}</b>event-driven</div><div class='card'><b>{s['needs_review']}</b>need review</div><div class='card'><b>{s['does_not_apply']}</b>do not apply</div><div class='card'><b>{e(s['next_deadline']['date']) if s['next_deadline'] else '-'}</b>next deadline" + (f"<br><small>{e(s['next_deadline']['obligation'])}</small>" if s["next_deadline"] else "") + "</div></div>")
    out.append("<h2>3. Review flags</h2><ul>" + "".join(f"<li><b>[{e(f['severity'])}] {e(f['code'])}</b> ({e(f['status'])}) {e(f['text'])}</li>" for f in res["review_flags"]) + "</ul>")
    asof = res["run"]["as_of"]; dated = sorted(((o["date"], r) for r in res["rows"] if r["status"] in ("Applies", "Likely applies (review)") for o in r["occurrences"]), key=lambda x: (x[0], x[1]["id"]))
    import datetime as _dt
    horizon = (_dt.date.fromisoformat(asof) + _dt.timedelta(days=60)).isoformat()
    over = [(d, r) for d, r in dated if d < asof]; soon = [(d, r) for d, r in dated if asof <= d <= horizon]
    out.append(f"<section aria-labelledby='due'><h2 id='due'>Coming due and overdue (as of {e(asof)})</h2><p>Overdue: <b>{len(over)}</b> · due within 60 days: <b>{len(soon)}</b></p><ul>" + "".join(f"<li>{e(d)} - {e(r['name'])} ({e(r['owner'])})" + (" <b>OVERDUE</b>" if d < asof else "") + "</li>" for d, r in (over + soon)[:15]) + "</ul></section>")
    cats = sorted({r["category"] for r in res["rows"]}); owners = sorted({r["owner"] for r in res["rows"]}); scopes_ = sorted({r["scope_name"] for r in res["rows"]}); sts_ = sorted({x["state"] for r in res["rows"] for x in r["states"]})
    sel = lambda i, lab, opts: f"<label>{lab} <select id='{i}'><option value=''>all</option>" + "".join(f"<option>{e(o)}</option>" for o in opts) + "</select></label> "
    out.append("<form id='filters' role='search' aria-label='Filter obligations' onsubmit='return false'>" + sel("f-status", "Status", ["Applies", "Likely applies (review)", "Insufficient information"]) + sel("f-category", "Category", cats) + sel("f-owner", "Owner", owners) + sel("f-scope", "Entity / scope", scopes_) + sel("f-state", "State", sts_) + "<label>Search <input id='f-text' type='search'></label> <span id='f-count' role='status' aria-live='polite'></span></form>")
    out.append("<h2>4. Size-triggered obligations</h2>" + _obl_table(sec["size"], cols_size, "t-size", "Threshold, premium basis year and source"))
    out.append("<h2>5. Recurring calendar</h2>")
    for q in ("Q1", "Q2", "Q3", "Q4", "Date to confirm"):
        rs = sorted([r for r in sec["calendar"] if r["quarter"] == q], key=lambda r: (r["occurrences"][0]["date"] if r["occurrences"] else "9", r["id"]))
        if rs: out.append(f"<h3>{e(q)}</h3>" + _obl_table(rs, cols_cal, "t-" + q.replace(' ', ''), f"Recurring obligations - {q}"))
    out.append("<h2>6. Ongoing, line-specific filings</h2>" + _obl_table(sec["ongoing"], cols_on, "t-on", "Ongoing filings"))
    out.append("<h2>7. Event-driven obligations</h2>" + _obl_table(sec["event"], cols_ev, "t-ev", "Event-driven obligations"))
    out.append("<h2>8. Coverage scope</h2><p><b>Assessed:</b> " + e(", ".join(f"{c['category']} ({c['kb_entries']})" for c in res["coverage"]["assessed"])) + "</p><p><b>Not assessed:</b></p><ul>" + "".join(f"<li>{e(c['area'])} - <small>{e(c['reason'])}</small></li>" for c in res["coverage"]["not_assessed"]) + "</ul>")
    out.append("<h2>9. Actions</h2><p>Exports: <code>obligations.xlsx</code>, <code>obligations.ics</code>, <code>obligations.pdf</code> in this run folder. Reminders at " + e(", ".join(map(str, res["reminder_offsets_days"]))) + " days are embedded in the .ics. <b>Jira / ServiceNow / Outlook / Teams: MOCKED only</b> (<code>rof push</code> writes payload files; nothing is sent to those systems).</p>")
    if legacy_cmp: out.append("<h3>Comparison with the legacy internal calendar (informational only; EX-15)</h3><table><caption class='mut'>Legacy calendar compared with KB output; no legacy value is used</caption><thead><tr><th>Legacy item</th><th>Legacy owner</th><th>Legacy date</th><th>KB match</th><th>Comparison</th></tr></thead><tbody>" + "".join(f"<tr>{''.join('<td>'+e(x)+'</td>' for x in (r['item'], r['owner_as_entered'], r['due_as_entered'], r['kb_match'], r['comparison']))}</tr>" for r in legacy_cmp) + "</tbody></table>")
    out.append(f"<h2>10. Disclaimer</h2><p>{e(res['disclaimer'])}</p><script>{JS}{FILTER_JS}</script></main></body></html>")
    Path(path).parent.mkdir(parents=True, exist_ok=True); Path(path).write_text("".join(out), encoding="utf-8")


# ------------------------------------------------------------------ export verification (every export must match results.json)
def verify_exports(res, xlsx=None, ics=None, pdf=None, html_path=None):
    """Returns a list of mismatches between the canonical results object and each export file. Empty list = consistent."""
    import re, subprocess
    bad = []; rows = res["rows"]; rid = res["run"]["run_id"]
    if xlsx:
        from openpyxl import load_workbook
        wb = load_workbook(xlsx); ws = wb["Calendar (all)"]; got = [r for r in ws.iter_rows(min_row=3, values_only=True) if r[0]]
        want = {(r["name"], r["scope_name"]): r for r in rows}
        if len(got) != len(rows): bad.append(f"xlsx has {len(got)} calendar rows, results has {len(rows)}")
        for g in got:
            r = want.get((g[0], g[1]))
            if not r: bad.append(f"xlsx row not in results: {g[0]}"); continue
            if g[3] != r["status"]: bad.append(f"xlsx status differs for {r['id']}: {g[3]} vs {r['status']}")
            if (g[5] or "") != (r["due_text"] or ""): bad.append(f"xlsx due text differs for {r['id']}")
            if g[10] != r["owner"]: bad.append(f"xlsx owner differs for {r['id']}")
        sm = {r[0]: r[1] for r in wb["Summary"].iter_rows(min_row=3, values_only=True)}
        if sm.get("Run ID") != rid or sm.get("Results hash") != res["results_hash"]: bad.append("xlsx summary run id / hash differs")
    if ics:
        t = Path(ics).read_text().replace("\r\n ", "")
        dates = sorted(re.findall(r"DTSTART;VALUE=DATE:(\d{8})", t)); want = sorted(o["date"].replace("-", "") for r in rows for o in r["occurrences"])
        if dates != want: bad.append(f"ics event dates differ ({len(dates)} vs {len(want)})")
        if t.count("BEGIN:VTODO") != sum(1 for r in rows if not r["occurrences"]): bad.append("ics VTODO count differs")
        if rid not in t: bad.append("ics lacks the run id")
    if pdf:
        txt = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True).stdout; flat = re.sub(r"\s+", "", txt)
        if rid not in flat: bad.append("pdf lacks the run id")
        for r in rows:
            if re.sub(r"\s+", "", r["name"])[:18] not in flat: bad.append(f"pdf missing row {r['id']}")
    if html_path:
        h = Path(html_path).read_text()
        if rid not in h: bad.append("html lacks the run id")
        for r in rows:
            if e(r["name"]) not in h: bad.append(f"html missing row {r['id']}")
        if h.count("class='detail'") < len([r for r in rows if r["kind"] in ("recurring", "ongoing", "event")]) : bad.append("html rule-logic panels missing")
    return bad

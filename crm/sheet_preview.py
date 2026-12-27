"""Read-only local evidence for the mock destination."""
from contextlib import closing
from html import escape
import json

if __package__:
    from .database import get_connection
else:
    from database import get_connection


def preview():
    with closing(get_connection()) as db, db:
        db.execute("BEGIN")
        counts = dict(db.execute("""SELECT state, count(*) FROM sheet_jobs
                                   WHERE target='mock' GROUP BY state"""))
        jobs = db.execute("""SELECT j.*, m.cells FROM sheet_jobs j LEFT JOIN mock_sheet m
                             ON m.row_number=j.lead_id+1 WHERE target='mock'
                             ORDER BY j.lead_id DESC LIMIT 50""").fetchall()
    rows = []
    for job in jobs:
        cells = json.loads(job["cells"]) if job["cells"] else ["—"] * 9
        state = job["state"]
        rows.append(f"""<tr><td data-label="Row">{job['lead_id']+1}</td><td data-label="Lead">{escape(cells[3])}
          <small>{escape(cells[0])}</small></td><td data-label="Service">{escape(cells[7])}</td>
          <td data-label="Sheet"><b class="{escape(state)}">{escape(state)}</b>
          <small>{escape(job['error'] or '')}</small></td><td data-label="Attempts">{job['attempts']}</td></tr>""")
    if not rows:
        rows.append('<tr><td colspan="5">No mock jobs yet. Submit a synthetic lead to begin.</td></tr>')
    waiting = counts.get("PENDING", 0) + counts.get("WRITING", 0)
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Lead delivery · Local Sheets mock</title>
<style>
@font-face{{font-family:"Space Grotesk";src:url(/fonts/spacegrotesk.woff2);font-weight:400 700;font-display:swap}}
@font-face{{font-family:"JetBrains Mono";src:url(/fonts/jetbrainsmono.woff2);font-display:swap}}
*{{box-sizing:border-box}} body{{margin:0;background:#060608;color:#f4f4f6;font:16px 'Space Grotesk',system-ui,sans-serif}}
main{{margin:4vh auto;width:92%;max-width:1220px}}header,section{{display:flex;align-items:center;gap:16px}}
header{{border-bottom:1px solid #37353d;padding-bottom:18px;font-weight:700;letter-spacing:1px}}
header span{{margin-left:auto;color:#b4b9c4;font-size:14px}}
i{{background:#c81e2b;color:white;border-radius:5px;font:700 17px 'Space Grotesk',system-ui,sans-serif;padding:9px 13px}}
h1{{font-size:clamp(30px,4vw,44px);letter-spacing:-1.3px;margin:26px 0 20px}}section{{flex-wrap:wrap;margin-bottom:24px}}
article,div{{background:#13151b;border:1px solid #36353d;border-radius:12px;overflow:auto}}
article{{padding:16px 21px;flex:1;min-width:145px;color:#b4b9c4;border-top:3px solid #c81e2b}}
strong{{display:block;font-size:34px;color:#fff}}table{{border-collapse:collapse;width:100%;text-align:left}}
th,td{{padding:15px 20px;border-bottom:1px solid #333239}}th{{background:#181b22;color:#fff;font-weight:550}}
td{{font-weight:550}}small{{display:block;font:14px 'JetBrains Mono',ui-monospace,monospace;color:#b4b9c4;margin-top:6px;overflow-wrap:anywhere}}
b{{font-size:12px;background:#45222a;color:#ff9da5;padding:5px 9px;border-radius:6px;letter-spacing:.5px}}
.DELIVERED{{color:#c1f3df;background:#15332c}}.FAILED{{color:white;background:#c81e2b}}
p{{color:#bfbbc6;font-size:14px}} div:focus-visible{{outline:3px solid #f05661}}
@media(max-width:850px){{header{{flex-wrap:wrap;font-size:14px}}header span{{margin:0;width:100%}}
section{{display:grid;grid-template-columns:repeat(2,1fr);gap:10px}} article{{min-width:0;padding:12px;font-size:14px}}
strong{{font-size:26px}}table,tbody,tr,td{{display:block}}thead{{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}}
tr{{padding:12px;border-bottom:2px solid #494851}}td{{padding:7px;overflow-wrap:anywhere;border:0}}
td:before{{content:attr(data-label);font-size:13px;font-weight:400;color:#bbb8c5;margin-right:10px}}
small{{font-size:13px}}}}
</style><main><header><i>BLACKWALL</i> LEAD CAPTURE <span>LOCAL SHEETS MOCK &nbsp; / &nbsp; SYNTHETIC DATA</span></header>
<h1>Lead delivery</h1><section><article>Queued leads, all time<strong>{sum(counts.values())}</strong></article>
<article>Delivered<strong>{counts.get('DELIVERED',0)}</strong></article>
<article>Waiting or writing<strong>{waiting}</strong></article>
<article>Needs review<strong>{counts.get('FAILED',0)}</strong></article></section>
<div tabindex="0" role="region" aria-label="Recent deliveries"><table aria-label="Mock spreadsheet delivery jobs"><thead><tr><th>Row</th><th>Name / submission ID</th><th>Service</th>
<th>Sheet status</th><th>Attempts</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<p>Latest 50 jobs · Refresh to update. Dashes indicate no stored row yet. CRM and email have separate delivery records.</p></main>"""

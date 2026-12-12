"""Local, read-only dashboard for the loaded VistaBalayan SQLite reporting target.

Run: python dashboard.py --port 8765
Open: http://127.0.0.1:8765/
Only the loaded SQLite tables are queried; raw, staged and transformed files are not read.
"""
from __future__ import annotations

import argparse
import html
import json
import sqlite3
from contextlib import closing
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

DEFAULT_DB = Path(__file__).resolve().parent / "pipeline" / "loaded" / "vistabalayan_reporting.sqlite"


def read_metrics(path: Path) -> dict:
    """Take one read-only snapshot. Never create or mutate the reporting database."""
    if not path.is_file():
        return {"state": "missing", "visitors": 0, "visitor_reports": 0,
                "accommodation_reports": 0, "establishments": 0, "months": [],
                "occupancy": None, "best_visitor": None, "best_occupancy": None,
                "latest_load": None}
    uri = "file:" + quote(str(path.resolve()).replace("\\", "/"), safe="/:.") + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        counts = db.execute("""
            SELECT (SELECT COUNT(*) FROM visitor_reports),
                   (SELECT COUNT(*) FROM accommodation_reports),
                   (SELECT COUNT(*) FROM establishments),
                   (SELECT COALESCE(SUM(total_visitors),0) FROM visitor_reports)
        """).fetchone()
        visitors, accommodations, establishments, total = counts
        month_rows = db.execute("""
            SELECT substr(report_date,1,7), COUNT(*), COALESCE(SUM(total_visitors),0)
            FROM visitor_reports
            WHERE report_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-*'
            GROUP BY substr(report_date,1,7)
            ORDER BY substr(report_date,1,7)
        """).fetchall()
        occupancy_rows = db.execute("""
            SELECT substr(report_date,1,7), COALESCE(SUM(occupied_rooms),0),
                   COALESCE(SUM(total_rooms),0)
            FROM accommodation_reports
            WHERE report_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-*'
            GROUP BY substr(report_date,1,7)
            ORDER BY substr(report_date,1,7)
        """).fetchall()
        overall = db.execute("""
            SELECT COALESCE(SUM(occupied_rooms),0), COALESCE(SUM(total_rooms),0)
            FROM accommodation_reports
        """).fetchone()
        try:
            latest = db.execute("""
                SELECT batch_id, load_end_ts FROM load_log
                WHERE status = ? ORDER BY load_end_ts DESC LIMIT 1
            """, ("SUCCESS",)).fetchone()
        except sqlite3.OperationalError as exc:
            if "no such table: load_log" not in str(exc):
                raise
            latest = None
        db.rollback()
    months = [{"period": p, "reports": n, "visitors": v} for p, n, v in month_rows]
    best_visitor = max(months, key=lambda m: (m["visitors"], -int(m["period"].replace("-", "")))) if months else None
    valid = [(p, occupied, rooms) for p, occupied, rooms in occupancy_rows if rooms > 0]
    best_occ = max(valid, key=lambda m: (m[1] / m[2], -int(m[0].replace("-", "")))) if valid else None
    return {"state": "ready" if any((visitors, accommodations, establishments)) else "empty",
            "visitors": total, "visitor_reports": visitors,
            "accommodation_reports": accommodations, "establishments": establishments,
            "months": months, "occupancy": overall[0] / overall[1] if overall[1] > 0 else None,
            "best_visitor": best_visitor,
            "best_occupancy": {"period": best_occ[0], "occupied": best_occ[1],
                               "rooms": best_occ[2], "rate": best_occ[1] / best_occ[2]} if best_occ else None,
            "latest_load": {"batch": latest[0], "at": latest[1]} if latest else None}


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def fmt_month(period: str | None) -> str:
    if not period:
        return "No reporting month"
    try:
        return datetime.strptime(period, "%Y-%m").strftime("%B %Y")
    except ValueError:
        return period


def trend_chart(months: list[dict]) -> str:
    rows = months[-8:]
    if not rows:
        return '<div class="chart-empty"><span class="empty-orb">◌</span><strong>No monthly reports yet</strong><span>Visitor activity will appear after a successful load.</span></div>'
    maximum = max(m["visitors"] for m in rows) or 1
    bars = []
    for m in rows:
        height = max(4, round(m["visitors"] / maximum * 100)) if m["visitors"] else 2
        label = fmt_month(m["period"])
        bars.append(f'<div class="bar-col" title="{esc(label)}: {m["visitors"]:,} visitors across {m["reports"]:,} reports" aria-label="{esc(label)}: {m["visitors"]:,} visitors">'
                    f'<span class="bar-value">{m["visitors"]:,}</span><div class="bar-track"><div class="bar" style="height:{height}%"></div></div>'
                    f'<span class="bar-label">{esc(fmt_month(m["period"]))}</span></div>')
    return '<div class="chart" role="img" aria-label="Monthly visitor totals, latest eight reporting months">' + ''.join(bars) + '</div>'


CSS = """
:root{font-family:Inter,ui-sans-serif,system-ui,-apple-system,'Segoe UI',sans-serif;color:#eaf3ef;background:#071611;font-synthesis:none}
*{box-sizing:border-box}body{margin:0;min-width:320px;background:radial-gradient(ellipse 850px 530px at 85% -20%,#164d3a 0%,transparent 72%),#071611}
a{color:inherit;text-decoration:none}button{font:inherit} .shell{height:100vh;min-height:690px;display:grid;grid-template-columns:218px minmax(0,1fr);max-width:1800px;margin:auto}
.sidebar{border-right:1px solid #244035;padding:30px 19px 23px;display:flex;flex-direction:column;background:#091c16}
.brand{display:flex;gap:11px;align-items:center;padding:2px 9px 36px}.brandmark{display:grid;place-items:center;width:36px;height:36px;border:1px solid #bce6bb;border-radius:11px;color:#d0edbf;background:#174c36;font-size:22px;font-weight:800}.brandtext{font-weight:800;letter-spacing:-.05em;font-size:18px}.brandsub{display:block;color:#8fac9c;font-size:10px;letter-spacing:.12em;text-transform:uppercase;font-weight:600;margin-top:2px}
.navlabel{padding:0 12px;color:#718c7c;font-size:10px;letter-spacing:.18em;text-transform:uppercase;font-weight:800;margin-bottom:13px}.navitem{display:flex;align-items:center;gap:12px;padding:13px 13px;border-radius:11px;font-weight:650;font-size:13px;background:#1d4736;color:#e0f1e5;box-shadow:inset 3px 0 #b4db8d}.navicon{font-size:17px;color:#b6db98;width:22px;text-align:center}.sidefoot{margin-top:auto;padding:17px 12px;border-top:1px solid #244035;color:#849e8d;font-size:11px;line-height:1.65}.pulse{display:inline-block;width:7px;height:7px;border-radius:50%;background:#9edb9f;box-shadow:0 0 10px #88df93;margin-right:7px}
.main{min-width:0;padding:25px clamp(22px,3vw,49px) 26px;display:flex;flex-direction:column;gap:17px;overflow:hidden}.topline{display:flex;justify-content:space-between;align-items:center;min-height:30px}.crumb{font-size:12px;color:#9bb3a4}.crumb b{color:#ecf8ef;font-weight:650}.topright{display:flex;align-items:center;gap:12px;color:#a8c3ae;font-size:11px}.badge{border:1px solid #365443;background:#142d22;border-radius:20px;padding:7px 11px;white-space:nowrap}.heading{display:flex;align-items:end;justify-content:space-between;gap:15px}.eyebrow{color:#a8d48d;font-size:10px;text-transform:uppercase;letter-spacing:.18em;font-weight:800}.heading h1{font-family:Georgia,'Times New Roman',serif;font-size:clamp(29px,3vw,42px);letter-spacing:-.04em;line-height:1;margin:8px 0 8px;font-weight:500}.heading p{font-size:12px;color:#9db3a4;margin:0}.refresh{background:#d1e8b2;color:#173325;font-weight:750;border:0;border-radius:10px;padding:11px 16px;cursor:pointer;white-space:nowrap}.refresh:hover{background:#e5f4d0}.state{padding:12px 17px;border:1px solid #8a7240;background:#3b301b;color:#f7dca4;border-radius:11px;font-size:12px}.state strong{display:block;margin-bottom:3px}.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}.card,.panel{background:linear-gradient(135deg,#11291f,#0e231b);border:1px solid #264438;border-radius:15px;min-width:0}.card{padding:18px 19px;position:relative;overflow:hidden}.card:before{content:'';position:absolute;inset:0 0 auto;height:2px;background:linear-gradient(90deg,#8ecb8d,transparent 70%);opacity:.7}.cardlabel{font-size:10px;letter-spacing:.12em;text-transform:uppercase;color:#9eb7a6;font-weight:750;display:flex;justify-content:space-between;align-items:center;gap:5px}.cardicon{font-size:17px;color:#a9d394;letter-spacing:0}.cardvalue{font-family:Georgia,serif;font-size:clamp(28px,2.7vw,40px);letter-spacing:-.045em;line-height:1.1;margin:13px 0 7px;color:#f3f7ef;white-space:nowrap}.cardnote{color:#94af9f;font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.grid{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(290px,1fr);gap:14px;flex:1;min-height:0}.panel{padding:20px 23px;display:flex;flex-direction:column;overflow:hidden}.panelhead{display:flex;justify-content:space-between;align-items:start;gap:10px}.panel h2{font-size:15px;letter-spacing:-.02em;margin:0;font-weight:700}.panelhint{font-size:11px;color:#87a291;margin:6px 0 0}.chip{font-size:10px;padding:7px 9px;border-radius:7px;background:#1e3b2d;color:#b6daab;white-space:nowrap}.chart{display:flex;align-items:stretch;gap:clamp(8px,1.6vw,24px);flex:1;min-height:120px;padding:26px 4px 5px;position:relative}.chart:before{content:'';position:absolute;left:0;right:0;top:28px;bottom:35px;background:repeating-linear-gradient(to bottom,transparent 0,transparent calc(25% - 1px),#284237 calc(25% - 1px),#284237 25%);pointer-events:none}.bar-col{min-width:0;flex:1;display:flex;flex-direction:column;align-items:center;justify-content:end;position:relative;z-index:1}.bar-value{height:20px;font-size:10px;color:#dbeccd;font-weight:700;white-space:nowrap}.bar-track{width:min(58px,70%);flex:1;min-height:0;display:flex;align-items:end}.bar{width:100%;border-radius:6px 6px 2px 2px;background:linear-gradient(180deg,#c6e7a2,#458f65);box-shadow:0 0 19px #81c28c25;min-height:3px}.bar-label{height:28px;display:flex;align-items:end;color:#91ad99;font-size:10px;white-space:nowrap}.chart-empty{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;color:#94b3a0;font-size:11px;text-align:center}.chart-empty strong{font-size:14px;color:#e9f4e8}.empty-orb{font-size:45px;color:#80b783;line-height:1}.panelfoot{border-top:1px solid #264438;padding-top:12px;color:#8da895;font-size:10px;display:flex;justify-content:space-between;gap:8px}
.right{display:grid;grid-template-rows:minmax(0,1fr) minmax(0,1fr);gap:14px;min-height:0}.spotlight{background:radial-gradient(circle at 100% 0,#275b3b 0,transparent 55%),linear-gradient(135deg,#1c4833,#132d23);border-color:#41644a}.feature{margin:auto 0}.feature .kicker{color:#b7dca5;font-size:10px;text-transform:uppercase;letter-spacing:.16em;font-weight:750}.feature strong{display:block;font-family:Georgia,serif;font-size:clamp(25px,2.5vw,38px);font-weight:500;letter-spacing:-.04em;margin:7px 0 4px;line-height:1.05}.feature .figure{font-size:15px;color:#d9edbb;font-weight:700}.feature small{display:block;color:#a5c6aa;font-size:10px;margin-top:7px}.meter{height:8px;background:#244e36;border-radius:10px;margin:12px 0 10px;overflow:hidden}.meter span{height:100%;display:block;background:linear-gradient(90deg,#73ba80,#c3e4a5);border-radius:10px}.foot{color:#71927d;font-size:10px;text-align:right;white-space:nowrap}
@media(max-width:1050px){.shell{grid-template-columns:170px 1fr}.sidebar{padding-left:11px;padding-right:11px}.main{padding:21px;gap:12px}.card{padding:15px 12px}.cardvalue{font-size:27px}.panel{padding:17px}.grid{grid-template-columns:minmax(0,1.25fr) minmax(250px,1fr)}}
@media(max-width:760px){.shell{height:auto;min-height:100vh;display:block}.sidebar{height:66px;padding:12px 18px;border-right:0;border-bottom:1px solid #244035;display:flex;flex-direction:row;align-items:center}.brand{padding:0}.navlabel,.navitem,.sidefoot{display:none}.main{overflow:visible;padding:22px 16px}.topright{display:none}.heading{align-items:center}.heading h1{font-size:32px}.refresh{padding:9px 11px}.stats{grid-template-columns:repeat(2,1fr)}.grid{display:block}.grid>.panel{height:330px}.right{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));grid-template-rows:235px;margin-top:12px}.feature strong{font-size:27px}.panel{padding:17px}.foot{text-align:left;white-space:normal}}
@media(max-width:480px){.right{display:flex;flex-direction:column}.right>.panel{min-height:218px}.cardvalue{font-size:29px}.heading h1{font-size:28px}.cardlabel{font-size:9px}}
"""


def render(metrics: dict) -> str:
    state = metrics["state"]
    warning = ""
    if state == "missing":
        warning = '<div class="state" role="status"><strong>No loaded database found</strong>Run the approved Load stage first. This dashboard reads only the local SQLite reporting target.</div>'
    elif state == "empty":
        warning = '<div class="state" role="status"><strong>No loaded records yet</strong>The reporting database exists, but its reporting tables have no data.</div>'
    best = metrics["best_visitor"]
    occ = metrics["best_occupancy"]
    rate = metrics["occupancy"]
    load = metrics["latest_load"]
    latest_text = f'Latest successful load · {esc(load["at"][:10])}' if load and load["at"] else 'Awaiting a successful load'
    cards = [
        ("Total visitors", f'{metrics["visitors"]:,}', "Across all loaded visitor reports", "♧"),
        ("Visitor reports", f'{metrics["visitor_reports"]:,}', "Loaded visitor report records", "▤"),
        ("Accommodation reports", f'{metrics["accommodation_reports"]:,}', "Room activity records", "▥"),
        ("Establishments", f'{metrics["establishments"]:,}', "Loaded establishment directory", "⌂"),
    ]
    card_html = ''.join(f'<article class="card"><div class="cardlabel">{esc(label)}<span class="cardicon" aria-hidden="true">{icon}</span></div><div class="cardvalue">{value}</div><div class="cardnote">{note}</div></article>' for label, value, note, icon in cards)
    best_name = fmt_month(best["period"]) if best else "Not available"
    occ_name = fmt_month(occ["period"]) if occ else "Not available"
    occ_pct = f'{occ["rate"]:.1%}' if occ else '—'
    ratio_pct = f'{rate:.1%}' if rate is not None else '—'
    bar_pct = min(100, max(0, rate * 100)) if rate is not None else 0
    best_detail = f'{best["visitors"]:,} visitors · {best["reports"]:,} reports' if best else 'No dated visitor reports loaded'
    occ_detail = f'{occ["occupied"]:,} occupied / {occ["rooms"]:,} available rooms' if occ else 'No month with available rooms'
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#071611"><title>VistaBalayan · Tourism overview</title><style>{CSS}</style></head><body>
<div class="shell"><aside class="sidebar"><div class="brand"><span class="brandmark" aria-hidden="true">V</span><div><span class="brandtext">VistaBalayan</span><span class="brandsub">Tourism intelligence</span></div></div><div class="navlabel">Workspace</div><div class="navitem" aria-current="page"><span class="navicon" aria-hidden="true">◫</span> Overview</div><div class="sidefoot"><span class="pulse"></span>Local reporting view<br>SQLite · read-only</div></aside>
<main class="main"><div class="topline"><div class="crumb">Workspace &nbsp;/&nbsp; <b>Overview</b></div><div class="topright"><span class="badge"><span class="pulse"></span>Local data</span><span>VistaBalayan Analytics</span></div></div>
<div class="heading"><div><span class="eyebrow">Tourism performance</span><h1>Destination overview</h1><p>A clearer view of visitor activity and accommodation performance.</p></div><form method="get" action="/"><button class="refresh" type="submit">↻ &nbsp;Refresh data</button></form></div>
{warning}<section class="stats" aria-label="Reporting totals">{card_html}</section>
<section class="grid" aria-label="Performance analysis"><article class="panel"><div class="panelhead"><div><h2>Visitor activity</h2><p class="panelhint">Monthly visitor totals · latest 8 reported months</p></div><span class="chip">Visitors</span></div>{trend_chart(metrics["months"])}<div class="panelfoot"><span>Source: loaded visitor_reports</span><span>{len(metrics["months"]):,} reported months</span></div></article>
<div class="right"><article class="panel spotlight"><div class="panelhead"><div><h2>Best visitor month</h2><p class="panelhint">Highest monthly visitor total</p></div><span class="chip">↗ Peak</span></div><div class="feature"><span class="kicker">Leading period</span><strong>{esc(best_name)}</strong><span class="figure">{f'{best["visitors"]:,} visitors' if best else '—'}</span><small>{esc(best_detail)}</small></div></article>
<article class="panel"><div class="panelhead"><div><h2>Occupancy performance</h2><p class="panelhint">Weighted by available rooms</p></div><span class="chip">Rooms</span></div><div class="feature"><span class="kicker">Overall occupancy</span><strong>{ratio_pct}</strong><div class="meter" role="meter" aria-label="Overall room occupancy" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{round(bar_pct)}"><span style="width:{bar_pct:.2f}%"></span></div><span class="figure">Best month · {esc(occ_name)} ({occ_pct})</span><small>{esc(occ_detail)}</small></div></article></div></section>
<div class="foot">{latest_text} &nbsp;·&nbsp; Local reporting snapshot &nbsp;·&nbsp; <a href="/privacy">Privacy &amp; terms</a></div></main></div></body></html>'''


class Handler(BaseHTTPRequestHandler):
    db_path = DEFAULT_DB

    def do_GET(self) -> None:
        route = self.path.split("?", 1)[0]
        if route not in ("/", "/api/summary", "/privacy"):
            self.send_error(404, "Not found")
            return
        if route == "/privacy":
            notice = (Path(__file__).resolve().parent / "documentation" / "privacy-and-terms.md").read_text(encoding="utf-8")
            content = ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
                       '<title>Privacy &amp; terms · VistaBalayan</title><style>body{max-width:76ch;margin:3rem auto;padding:0 1rem;'
                       'font:16px/1.6 system-ui;color:#eaf3ef;background:#071611}a{color:#c6e7a2}pre{white-space:pre-wrap;'
                       'font:inherit}</style><a href="/">← Dashboard</a><pre>' + html.escape(notice) + '</pre></html>').encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(content)
            return
        try:
            metrics = read_metrics(self.db_path)
        except (sqlite3.Error, OSError, ValueError) as exc:
            self.log_error("Reporting database unavailable: %s", exc)
            self.send_error(503, "Reporting database unavailable")
            return
        api = route == "/api/summary"
        content = (json.dumps(metrics, ensure_ascii=False) if api else render(metrics)).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8" if api else "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self) -> None:
        self.send_error(405, "Read-only dashboard")


def main() -> None:
    parser = argparse.ArgumentParser(description="Local read-only VistaBalayan dashboard")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="Loaded SQLite reporting database")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    Handler.db_path = args.db
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"VistaBalayan dashboard: http://127.0.0.1:{args.port}/", flush=True)
    print(f"Read-only SQLite: {args.db}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

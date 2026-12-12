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


def fmt_chart_month(period: str | None) -> str:
    if not period:
        return "Unknown"
    try:
        return datetime.strptime(period, "%Y-%m").strftime("%b %Y")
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
        month, _, year = fmt_chart_month(m["period"]).partition(" ")
        bar_label = f'{esc(month)}<span class="bar-year">{esc(year)}</span>' if year else esc(month)
        bars.append(f'<div class="bar-col" title="{esc(label)}: {m["visitors"]:,} visitors across {m["reports"]:,} reports" aria-label="{esc(label)}: {m["visitors"]:,} visitors">'
                    f'<span class="bar-value">{m["visitors"]:,}</span><div class="bar-track"><div class="bar" style="height:{height}%"></div></div>'
                    f'<span class="bar-label">{bar_label}</span></div>')
    return '<div class="chart" role="img" aria-label="Monthly visitor totals, latest eight reporting months">' + ''.join(bars) + '</div>'


CSS = Path(__file__).with_name("dashboard.css").read_text(encoding="utf-8")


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

    occ_detail = f'{occ["occupied"]:,} occupied / {occ["rooms"]:,} available rooms' if occ else 'No month with available rooms'
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#e3e9ef"><title>VistaBalayan · Tourism overview</title><style>{CSS}</style></head><body>
<div class="shell"><aside class="sidebar"><div class="brand"><span class="brandmark" aria-hidden="true">V</span><div><span class="brandtext">VistaBalayan</span><span class="brandsub">Tourism intelligence</span></div></div><div class="navlabel">Workspace</div><div class="navitem" aria-current="page"><span class="navicon" aria-hidden="true">◫</span> Overview</div><div class="sidefoot"><span class="pulse"></span>Local reporting view<br>SQLite · read-only</div></aside>
<main class="main"><div class="topline"><div class="crumb">Workspace &nbsp;/&nbsp; <b>Overview</b></div><div class="topright"><span class="badge"><span class="pulse"></span>Local data</span><span>VistaBalayan Analytics</span></div></div>
<div class="heading"><div><span class="eyebrow">Tourism performance</span><h1>Destination overview</h1><p>A clearer view of visitor activity and accommodation performance.</p></div><form method="get" action="/"><button class="refresh" type="submit">↻ &nbsp;Refresh data</button></form></div>
{warning}<section class="stats" aria-label="Reporting totals">{card_html}</section>
<section class="grid" aria-label="Performance analysis"><article class="panel"><div class="panelhead"><div><h2>Visitor activity</h2><p class="panelhint">Monthly visitor totals · latest 8 reported months</p></div><span class="chip">Visitors</span></div>{trend_chart(metrics["months"])}<div class="panelfoot"><span>Source: loaded visitor_reports</span><span>{len(metrics["months"]):,} reported months</span></div></article>
<div class="right"><article class="panel spotlight"><div class="panelhead"><div><h2>Best visitor month</h2><p class="panelhint">Highest monthly visitor total</p></div><span class="chip">↗ Peak</span></div><div class="feature"><span class="kicker">Leading period</span><strong>{esc(best_name)}</strong><span class="figure">{f'{best["visitors"]:,} visitors · {best["reports"]:,} reports' if best else 'No dated reports'}</span></div></article>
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
                       'font:16px/1.6 system-ui;color:#233a48;background:#e3e9ef}a{color:#193364}pre{white-space:pre-wrap;'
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

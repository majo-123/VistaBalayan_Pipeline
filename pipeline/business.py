"""Pure business transformations for approved Stage 2 rows.

These functions deliberately operate on transformed rows only. They do not access
Supabase or mutate source data and are safe to use in a later load adapter.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable


def enrich_reports(reports: Iterable[dict[str, Any]], establishments: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    lookup = {str(row.get("id", row.get("establishment_id", ""))): row for row in establishments}
    output = []
    for report in reports:
        parent = lookup.get(str(report.get("establishment_id", "")))
        if not parent:
            continue
        row = dict(report)
        row["establishment_name"] = parent.get("name", parent.get("establishment_name"))
        row["establishment_type"] = parent.get("type", parent.get("establishment_type"))
        output.append(row)
    return output


def monthly_visitors(reports: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    totals: defaultdict[tuple[str, str, str], int] = defaultdict(int)
    for row in reports:
        date = str(row.get("report_date", ""))
        if len(date) < 7:
            continue
        key = (date[:4], date[5:7], str(row.get("establishment_id", "")))
        totals[key] += int(row.get("total_visitors", 0) or 0)
    return [{"report_year": year, "report_month": month, "establishment_id": establishment, "monthly_visitors": total}
            for (year, month, establishment), total in sorted(totals.items())]


def monthly_occupancy(reports: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    totals: defaultdict[tuple[str, str, str], list[int]] = defaultdict(lambda: [0, 0])
    for row in reports:
        date = str(row.get("report_date", ""))
        if len(date) < 7:
            continue
        key = (date[:4], date[5:7], str(row.get("establishment_id", "")))
        totals[key][0] += int(row.get("occupied_rooms", 0) or 0)
        totals[key][1] += int(row.get("total_rooms", 0) or 0)
    return [{"report_year": year, "report_month": month, "establishment_id": establishment,
             "monthly_occupied_rooms": values[0], "monthly_total_rooms": values[1],
             "monthly_occupancy_rate": round(values[0] / values[1] * 100, 4) if values[1] else None}
            for (year, month, establishment), values in sorted(totals.items())]

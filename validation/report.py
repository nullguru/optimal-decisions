"""Render validation reports: JSON to disk + a human-readable table to stdout."""

import json
import os
from datetime import datetime, timezone

_DIR = os.path.dirname(os.path.abspath(__file__))
_REPORTS = os.path.join(_DIR, "reports")


def save_report(report: dict) -> str:
    os.makedirs(_REPORTS, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = os.path.join(_REPORTS, f"accuracy_{ts}.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
    return path


def _fmt(n) -> str:
    try:
        n = float(n)
    except (TypeError, ValueError):
        return str(n)
    if abs(n) >= 1e5:
        return f"Rs.{n/1e5:.2f}L"
    return f"Rs.{n/1e3:.1f}K"


def render_text(report: dict) -> str:
    o = report.get("overall", {})
    lines = []
    lines.append("=" * 68)
    lines.append(f"  RESALE ACCURACY REPORT  (source: {report['source']})")
    lines.append("=" * 68)
    lines.append(f"  Scored: {report['n_scored']}   Skipped: {report['n_skipped']}")
    if o:
        lines.append(f"  MAPE: {o['mape']}%   Median APE: {o['median_ape']}%   "
                     f"Within +-20%: {o['pct_within_20']}%   Bias: {o['signed_bias']:+}%")
    banner = "PASS" if report.get("passed") else "FAIL"
    lines.append(f"  Target: >={report['threshold_pct_within_20']}% within +-20%  ->  [{banner}]")
    lines.append("-" * 68)
    lines.append(f"  {'Car':<28}{'Age':>4}{'Predicted':>12}{'Actual':>12}{'Err%':>8}")
    lines.append("-" * 68)
    for s in report.get("listings", []):
        car = f"{s['brand']} {s['model']} {s['variant']}".strip()[:27]
        flag = "" if s["within_20pct"] else "  !"
        lines.append(f"  {car:<28}{str(s['age_years']):>4}{_fmt(s['predicted']):>12}"
                     f"{_fmt(s['actual']):>12}{s['error_pct']:>7}%{flag}")
    lines.append("-" * 68)
    lines.append("  By brand tier:")
    for tier, agg in report.get("by_brand_tier", {}).items():
        lines.append(f"    {tier:<12} n={agg['n']:<3} MAPE={agg['mape']}%  within20={agg['pct_within_20']}%")
    lines.append("  By age band:")
    for ab, agg in report.get("by_age_band", {}).items():
        lines.append(f"    {ab:<12} n={agg['n']:<3} MAPE={agg['mape']}%  within20={agg['pct_within_20']}%")
    if report.get("skipped"):
        lines.append(f"  Skipped (unscorable): {len(report['skipped'])} listing(s)")
    lines.append("=" * 68)
    return "\n".join(lines)

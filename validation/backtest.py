"""
Backtest the resale model against real listings, fit a market calibration on a
training split, and check it on a held-out split.

What is compared: the model's value for "a car that costs X new today, after N
years and K km" against the real asking price of such a car on Spinny/Cars24
today. Both are in today's rupees. Asking prices are DEALER RETAIL prices, so
the calibrated model predicts dealer retail; what an owner gets when selling is
lower by the dealer's spread, which the app applies separately as an
adjustable assumption (`sell_discount`) — it cannot be measured from listings.

Run:
    .venv/bin/python -m validation.backtest            # fit + write calibration.json + report
    .venv/bin/python -m validation.backtest --check    # evaluate only, write nothing
"""

import hashlib
import json
import math
import os
import sys
from collections import defaultdict
from datetime import date
from statistics import median

from devices.car.depreciation import calculate_resale_value, get_brand_tier

_DIR = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(_DIR, "fixtures", "market_listings.json")
CALIBRATION = os.path.join(_DIR, "calibration.json")
REPORTS = os.path.join(_DIR, "reports")

AGE_KNOTS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 14]
SHRINK_N = 20       # pull thin age bands toward "no correction"
TIER_SHRINK_N = 60  # pull thin brand tiers harder
MODEL_MIN_N = 15    # per-model factors only where there is enough data...
MODEL_SHRINK_N = 40 # ...and shrunk hard toward the tier
TEST_SHARE = 0.3


def load(path=FIXTURE):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def is_test(listing) -> bool:
    """Stable 70/30 split on the listing id, so reruns give the same split."""
    h = hashlib.sha1(("%s:%s" % (listing["source"], listing["listing_id"])).encode()).hexdigest()
    return int(h[:8], 16) / 0xFFFFFFFF < TEST_SHARE


def predict(listing, calibrated: bool) -> float:
    return calculate_resale_value(
        purchase_price=listing["original_ex_showroom"],
        age_years=listing["age_years"],
        km_driven=listing["km_driven"],
        brand=listing["brand"], model=listing["model"],
        fuel_type=listing["fuel_type"], num_owners=listing["num_owners"],
        registration_city=listing.get("registration_city", listing["city"]),
        calibrated=calibrated,
    )["estimated_resale_value"]


# ── fitting ───────────────────────────────────────────────────────────────────

def _band(age: float, knot: float) -> bool:
    half = 0.5 if knot <= 10 else 1.0
    return knot - half <= age < knot + half or (knot == AGE_KNOTS[-1] and age >= knot)


def fit(train: list) -> dict:
    """Median log(actual / model) by age band, then by brand tier."""
    base = [(l, math.log(l["asking_price"] / predict(l, calibrated=False))) for l in train]
    age_factors = []
    for k in AGE_KNOTS:
        logs = [r for l, r in base if _band(l["age_years"], k)]
        if not logs:
            continue
        n = len(logs)
        age_factors.append([k, median(logs) * n / (n + SHRINK_N), n])
    # Smooth neighbouring bands (weights 1-2-1, scaled by sample size) so the
    # curve has no single-band wiggles that would fake a "best year to sell".
    smooth = []
    for i, (k, v, n) in enumerate(age_factors):
        num = den = 0.0
        for j, w in ((i - 1, 1), (i, 2), (i + 1, 1)):
            if 0 <= j < len(age_factors):
                ww = w * age_factors[j][2]
                num += ww * age_factors[j][1]
                den += ww
        smooth.append([k, round(math.exp(num / den), 4), n])
    age_factors = smooth

    def age_f(a):
        return _interp(a, [[0, 1.0]] + [[k, f] for k, f, _ in age_factors])

    by_tier = defaultdict(list)
    for l, r in base:
        by_tier[get_brand_tier(l["brand"])].append(r - math.log(age_f(l["age_years"])))
    tier_factors = {}
    for t, logs in sorted(by_tier.items()):
        n = len(logs)
        tier_factors[t] = [round(math.exp(median(logs) * n / (n + TIER_SHRINK_N)), 4), n]
    def tier_f(l):
        return tier_factors.get(get_brand_tier(l["brand"]), [1.0])[0]

    by_model = defaultdict(list)
    for l, r in base:
        by_model["%s %s" % (l["brand"], l["model"])].append(
            r - math.log(age_f(l["age_years"])) - math.log(tier_f(l)))
    model_factors = {}
    for m, logs in sorted(by_model.items()):
        n = len(logs)
        if n >= MODEL_MIN_N:
            model_factors[m] = [round(math.exp(median(logs) * n / (n + MODEL_SHRINK_N)), 4), n]
    return {"age_factors": age_factors, "tier_factors": tier_factors, "model_factors": model_factors}


def _interp(x, pts):
    if x <= pts[0][0]:
        return pts[0][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return pts[-1][1]


# ── scoring ───────────────────────────────────────────────────────────────────

def _q(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    i = (len(xs) - 1) * p
    lo, hi = int(math.floor(i)), int(math.ceil(i))
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def metrics(rows: list) -> dict:
    """rows: (listing, predicted). Ratio = actual / predicted."""
    if not rows:
        return {"n": 0}
    ratios = [l["asking_price"] / p for l, p in rows]
    errs = [(p - l["asking_price"]) / l["asking_price"] for l, p in rows]
    ape = [abs(e) for e in errs]
    return {
        "n": len(rows),
        "mape": round(100 * sum(ape) / len(ape), 1),
        "median_ape": round(100 * median(ape), 1),
        "within_10": round(100 * sum(a <= 0.10 for a in ape) / len(ape), 1),
        "within_20": round(100 * sum(a <= 0.20 for a in ape) / len(ape), 1),
        "bias": round(100 * median(errs), 1),
        "ratio_p10": round(_q(ratios, 0.10), 3),
        "ratio_p50": round(_q(ratios, 0.50), 3),
        "ratio_p90": round(_q(ratios, 0.90), 3),
    }


def _age_band(a):
    return "0-2y" if a < 2.5 else "3-4y" if a < 4.5 else "5-7y" if a < 7.5 else "8-10y" if a < 10.5 else "11y+"


def breakdown(rows, key) -> dict:
    groups = defaultdict(list)
    for l, p in rows:
        groups[key(l)].append((l, p))
    return {k: metrics(v) for k, v in sorted(groups.items())}


def evaluate(listings, calibrated: bool) -> dict:
    rows = [(l, predict(l, calibrated)) for l in listings]
    return {
        "overall": metrics(rows),
        "by_source": breakdown(rows, lambda l: l["source"]),
        "by_age": breakdown(rows, lambda l: _age_band(l["age_years"])),
        "by_tier": breakdown(rows, lambda l: get_brand_tier(l["brand"])),
        "by_match": breakdown(rows, lambda l: "exact trim" if l["match_quality"] == "trim" else "approx price"),
        "by_model": breakdown(rows, lambda l: "%s %s" % (l["brand"], l["model"])),
        "rows": rows,
    }


# ── run ───────────────────────────────────────────────────────────────────────

def run(write: bool = True) -> dict:
    data = load()
    listings = data["listings"]
    train = [l for l in listings if not is_test(l)]
    test = [l for l in listings if is_test(l)]
    fit_rows = [l for l in train if l["match_quality"] == "trim"]

    from devices.car import depreciation as dep
    dep.set_market_calibration(None)          # fit against the raw model
    before = evaluate(test, calibrated=False)
    cal = fit(fit_rows)

    # Cross-source check: fit on one site, test on the other.
    cross = {}
    for a, b in (("spinny", "cars24"), ("cars24", "spinny")):
        dep.set_market_calibration(fit([l for l in listings if l["source"] == a and l["match_quality"] == "trim"]))
        cross["fit %s, test %s" % (a, b)] = metrics(
            [(l, predict(l, True)) for l in listings if l["source"] == b])

    dep.set_market_calibration(cal)
    after = evaluate(test, calibrated=True)
    ratios = [l["asking_price"] / p for l, p in after["rows"]]
    band = {"low": round(_q(ratios, 0.10), 3), "high": round(_q(ratios, 0.90), 3)}

    calibration = {
        "as_of": data.get("as_of"),
        "fitted_on": date.today().isoformat(),
        "basis": "dealer asking prices on Spinny and Cars24, today's rupees",
        "n_listings": len(listings), "n_train": len(fit_rows), "n_test": len(test),
        "age_factors": cal["age_factors"],
        "tier_factors": cal["tier_factors"],
        "model_factors": cal["model_factors"],
        "resale_band": band,
        "holdout_before": before["overall"],
        "holdout_after": after["overall"],
        "cross_source": cross,
    }
    if write:
        with open(CALIBRATION, "w", encoding="utf-8") as f:
            json.dump(calibration, f, indent=1)
        os.makedirs(REPORTS, exist_ok=True)
        path = os.path.join(REPORTS, "backtest-%s.md" % date.today().isoformat())
        md = report_md(data, calibration, before, after)
        with open(path, "w", encoding="utf-8") as f:
            f.write(md)
        with open(os.path.join(_DIR, "BACKTEST.md"), "w", encoding="utf-8") as f:
            f.write(md)   # latest report, tracked in git (reports/ is ignored)
        calibration["report"] = path
    else:
        dep.set_market_calibration(dep.load_market_calibration())
    return {"calibration": calibration, "before": before, "after": after}


def _table(title, before: dict, after: dict) -> str:
    out = ["", "### " + title, "",
           "| group | n | MAPE before | MAPE after | within ±20% before | after | median actual/model after |",
           "|---|---:|---:|---:|---:|---:|---:|"]
    for k in after:
        b, a = before.get(k, {}), after[k]
        out.append("| %s | %d | %s%% | %s%% | %s%% | %s%% | %s |" % (
            k, a["n"], b.get("mape"), a["mape"], b.get("within_20"), a["within_20"], a["ratio_p50"]))
    return "\n".join(out)


def report_md(data, cal, before, after) -> str:
    b, a = before["overall"], after["overall"]
    lines = [
        "# Resale backtest — %s" % cal["fitted_on"], "",
        "**Data:** %d real listings (Spinny API + Cars24 model pages, fetched %s), each matched to "
        "today's ex-showroom price of the closest variant on CarWale. Dropped: %s." % (
            cal["n_listings"], data.get("as_of"), data.get("dropped")), "",
        "**Question asked of the model:** a car that costs X new today — what is it worth after N years "
        "and K km? Compared with the real asking price (dealer retail, today's rupees).", "",
        "**Method:** stable 70/30 split by listing id. Calibration (an age curve, brand-tier and per-model factors) "
        "is fitted on %d training listings with an exact trim match; every number below is on the "
        "%d held-out listings." % (cal["n_train"], cal["n_test"]), "",
        "## Headline (held-out)", "",
        "| | before | after |", "|---|---:|---:|",
        "| MAPE | %s%% | %s%% |" % (b["mape"], a["mape"]),
        "| median abs. error | %s%% | %s%% |" % (b["median_ape"], a["median_ape"]),
        "| within ±10%% | %s%% | %s%% |" % (b["within_10"], a["within_10"]),
        "| within ±20%% | %s%% | %s%% |" % (b["within_20"], a["within_20"]),
        "| median bias (model − actual) | %s%% | %s%% |" % (b["bias"], a["bias"]),
        "| actual / model, p10 – p90 | %s – %s | %s – %s |" % (
            b["ratio_p10"], b["ratio_p90"], a["ratio_p10"], a["ratio_p90"]),
        "",
        "The app's resale range now uses the held-out p10–p90 band: **×%s to ×%s**." % (
            cal["resale_band"]["low"], cal["resale_band"]["high"]),
        "", "## Cross-source check (fit on one site, test on the other)", "",
        "| | n | MAPE | within ±20% | median actual/model |", "|---|---:|---:|---:|---:|",
    ]
    for k, m in cal["cross_source"].items():
        lines.append("| %s | %d | %s%% | %s%% | %s |" % (k, m["n"], m["mape"], m["within_20"], m["ratio_p50"]))
    lines += ["", "## Fitted calibration", "",
              "Age factors (multiply the old model): " + ", ".join(
                  "%sy ×%s (n=%d)" % (k, f, n) for k, f, n in cal["age_factors"]),
              "", "Brand-tier factors: " + ", ".join(
                  "%s ×%s (n=%d)" % (t, f, n) for t, (f, n) in cal["tier_factors"].items()),
              "", "Model factors (on top of the tier; shrunk toward 1): " + ", ".join(
                  "%s ×%s (n=%d)" % (m, f, n) for m, (f, n) in cal["model_factors"].items()),
              "", "## Breakdowns (held-out)"]
    for title, key in (("By site", "by_source"), ("By age", "by_age"),
                       ("By brand tier", "by_tier"), ("By price match", "by_match"),
                       ("By model", "by_model")):
        lines.append(_table(title, before[key], after[key]))
    lines += ["", "## Caveats", "",
              "- Asking prices are dealer retail. An owner selling gets less; the app subtracts an "
              "adjustable dealer spread (default 12%), which these listings cannot measure.",
              "- New prices are today's, so this measures value in today's rupees. A car bought years ago "
              "cost less in rupees then (inflation), and small cars got cheaper after the Sept 2025 GST cut.",
              "- Where a trim is no longer sold (e.g. Hyundai's SX → HX rename), the new price is the "
              "middle of the range for that fuel and gearbox (\"approx price\" above).",
              "- Running costs (fuel, insurance, servicing) cannot be backtested from listings.",
              "- One snapshot in time; used-car prices move with the market.", ""]
    return "\n".join(lines)


def main(argv):
    res = run(write="--check" not in argv)
    c = res["calibration"]
    print(json.dumps({k: c[k] for k in ("n_listings", "n_train", "n_test", "resale_band",
                                         "holdout_before", "holdout_after", "cross_source")}, indent=1))
    print("age factors", c["age_factors"])
    print("tier factors", c["tier_factors"])
    if c.get("report"):
        print("report:", c["report"])


if __name__ == "__main__":
    main(sys.argv[1:])

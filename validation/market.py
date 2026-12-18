"""
Build a backtest dataset from real used-car listings.

Sources (fetched once, cached as raw files, then parsed here):
  - Spinny   — its listing API (api.spinny.com/v3/api/listing/v3/)
  - Cars24   — model pages (www.cars24.com/buy-used-<make>-<model>-cars-<city>/),
               which embed the listing cards in the page
  - CarWale  — new-car model pages, which list today's ex-showroom price of
               every variant on sale

Each used listing is matched to the closest variant on sale today (same fuel
and gearbox, most trim words in common). The model is then asked: "a car that
costs X new today — what is it worth after N years and K km?", and the answer
is compared with the real asking price. Everything is in today's rupees, the
same convention the app's planner uses.

Run:
    .venv/bin/python -m validation.market fetch  <raw_dir>
    .venv/bin/python -m validation.market build  <raw_dir> [--out PATH]
    .venv/bin/python -m validation.market catalog <raw_dir>   # car picker: devices/car/catalog.json
"""

import glob
import json
import os
import re
import sys
import time
from datetime import date
from statistics import median

_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT = os.path.join(_DIR, "fixtures", "market_listings.json")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

# Models we can price new today: (brand as the model knows it, model) -> CarWale page.
CARWALE = {
    ("maruti", "swift"): "maruti-suzuki/swift",
    ("maruti", "baleno"): "maruti-suzuki/baleno",
    ("maruti", "dzire"): "maruti-suzuki/dzire",
    ("maruti", "brezza"): "maruti-suzuki/brezza",
    ("maruti", "ertiga"): "maruti-suzuki/ertiga",
    ("maruti", "wagon r"): "maruti-suzuki/wagon-r",
    ("maruti", "grand vitara"): "maruti-suzuki/grand-vitara",
    ("maruti", "fronx"): "maruti-suzuki/fronx",
    ("maruti", "alto k10"): "maruti-suzuki/alto-k10",
    ("hyundai", "creta"): "hyundai/creta",
    ("hyundai", "venue"): "hyundai/venue",
    ("hyundai", "i20"): "hyundai/i20",
    ("hyundai", "verna"): "hyundai/verna",
    ("hyundai", "grand i10 nios"): "hyundai/grand-i10-nios",
    ("hyundai", "aura"): "hyundai/aura",
    ("tata", "nexon"): "tata/nexon",
    ("tata", "punch"): "tata/punch",
    ("tata", "harrier"): "tata/harrier",
    ("tata", "altroz"): "tata/altroz",
    ("tata", "tiago"): "tata/tiago",
    ("tata", "safari"): "tata/safari",
    ("mahindra", "xuv700"): "mahindra/xuv-7xo",
    ("mahindra", "scorpio n"): "mahindra/scorpio-n",
    ("mahindra", "xuv 3xo"): "mahindra/xuv-3xo",
    ("kia", "seltos"): "kia/seltos",
    ("kia", "sonet"): "kia/sonet",
    ("honda", "city"): "honda/city",
    ("honda", "amaze"): "honda/amaze",
    ("toyota", "innova crysta"): "toyota/innova-crysta",
    ("toyota", "fortuner"): "toyota/fortuner",
    ("toyota", "urban cruiser hyryder"): "toyota/urban-cruiser-hyryder",
    ("toyota", "glanza"): "toyota/glanza",
    ("mg", "hector"): "mg/hector",
    ("mg", "astor"): "mg/astor",
    ("skoda", "kushaq"): "skoda/kushaq",
    ("skoda", "slavia"): "skoda/slavia",
    ("volkswagen", "taigun"): "volkswagen/taigun",
    ("volkswagen", "virtus"): "volkswagen/virtus",
    ("renault", "kwid"): "renault/kwid",
    ("renault", "kiger"): "renault/kiger",
    ("jeep", "compass"): "jeep/compass",
}

# Listing model names that mean the same car as a CARWALE key.
MODEL_ALIASES = {
    "wagonr": "wagon r", "wagon r 1.0": "wagon r", "new wagon-r": "wagon r",
    "wagon-r": "wagon r", "swift dzire": "dzire", "vitara brezza": "brezza",
    "new i20": "i20", "elite i20": "i20", "grand i10 nios": "grand i10 nios",
    "xuv 700": "xuv700", "xuv7xo": "xuv700", "xuv 7xo": "xuv700",
    "scorpio-n": "scorpio n", "xuv3xo": "xuv 3xo", "xuv 3xo": "xuv 3xo",
    "hyryder": "urban cruiser hyryder", "urban cruiser hyryder": "urban cruiser hyryder",
    "innova crysta": "innova crysta", "new city": "city", "city 4th generation": "city",
    "city 5th generation": "city", "new safari": "safari", "alto k10": "alto k10",
}

BRAND_ALIASES = {"maruti suzuki": "maruti", "tata motors": "tata", "mg motor": "mg",
                 "vw": "volkswagen"}

SPINNY_CITIES = ["delhi-ncr", "bangalore", "mumbai", "pune", "hyderabad"]
CARS24_CITIES = ["delhi-ncr", "bangalore", "mumbai"]
CARS24_MODELS = ["hyundai-creta", "maruti-swift", "maruti-baleno", "tata-nexon",
                 "honda-city", "kia-seltos", "mahindra-xuv700", "toyota-innova-crysta",
                 "hyundai-venue", "maruti-brezza", "hyundai-i20", "maruti-dzire",
                 "jeep-compass", "toyota-fortuner"]

NCR = {"delhi", "new delhi", "noida", "gurgaon", "gurugram", "faridabad",
       "ghaziabad", "greater noida", "delhi ncr", "delhi-ncr"}
# RTO codes of the NCR districts where the 10/15-year age limits apply.
NCR_RTO_PREFIXES = ("DL",)
NCR_RTOS = {"HR26", "HR29", "HR38", "HR51", "HR55", "HR72", "HR76", "HR87", "HR98",
            "UP13", "UP14", "UP16"}


def registered_in_ncr(rto: str) -> bool:
    rto = (rto or "").upper()
    return rto.startswith(NCR_RTO_PREFIXES) or rto[:4] in NCR_RTOS


CITY_MAP = {"bengaluru": "bangalore", "navi mumbai": "mumbai", "thane": "mumbai",
            "secunderabad": "hyderabad", "pimpri-chinchwad": "pune"}


# ── normalising ───────────────────────────────────────────────────────────────

def norm_brand(b: str) -> str:
    b = (b or "").lower().strip()
    return BRAND_ALIASES.get(b, b)


def norm_model(m: str) -> str:
    m = re.sub(r"\s+", " ", (m or "").lower().strip())
    return MODEL_ALIASES.get(m, m)


def norm_fuel(f: str) -> str:
    f = (f or "").lower()
    if "electric" in f or f == "ev":
        return "ev"
    if "cng" in f:
        return "cng"
    if "hybrid" in f:
        return "hybrid"
    if "diesel" in f:
        return "diesel"
    return "petrol"


def norm_trans(t: str) -> str:
    t = (t or "").lower()
    return "manual" if t.startswith("man") or t == "mt" else "automatic"


def norm_city(c: str) -> str:
    c = (c or "").lower().strip()
    if c in NCR:
        return "delhi"
    return CITY_MAP.get(c, c)


_NOISE = {"petrol", "diesel", "cng", "electric", "ev", "hybrid", "manual", "automatic",
          "at", "mt", "amt", "ags", "dct", "cvt", "ivt", "tc", "dsg", "o", "opt",
          "bs", "bsiv", "bsvi", "bs6", "bs4", "ii", "plus+", "dual", "tone", "dt",
          "mild", "strong", "smart", "4x2", "2wd", "(o)", "turbo", "gdi", "crdi",
          "mpi", "tgdi", "kappa", "vtvt", "i-vtec", "revotron", "revotorq", "ivtec",
          "with", "and", "new", "edition", "speed", "matte", "knight", "black",
          "dark", "l"}


def trim_tokens(name: str) -> set:
    s = name.lower().replace("(", " ").replace(")", " ").replace("+", " plus ")
    s = re.sub(r"\b(4x4|4wd)\b", " awd ", s)  # listings say 4x4, CarWale says AWD
    toks = set(re.findall(r"[a-z][a-z0-9\-]*", s))
    return {t for t in toks if t not in _NOISE}


# ── new-car prices (CarWale) ──────────────────────────────────────────────────

def variant_fuel(name: str) -> str:
    """Fuel from a CarWale variant name. Mild hybrids ("Smart Hybrid", "Mild Hybrid")
    run on their engine's fuel; "Hybrid (Electric + Petrol)" / e:HEV is a strong hybrid."""
    low = name.lower()
    if "mild hybrid" in low or "smart hybrid" in low:
        return "diesel" if "diesel" in low else "petrol"
    if "hybrid" in low or "e:hev" in low:
        return "hybrid"
    if "electric" in low or "kwh" in low:
        return "ev"
    if "cng" in low:
        return "cng"
    return "diesel" if "diesel" in low else "petrol"


def parse_carwale(html: str) -> list:
    """Every variant on sale today: name, fuel, gearbox, ex-showroom price."""
    dec = json.JSONDecoder()
    best = None
    for m in re.finditer(r'"versions":\[', html):
        try:
            arr, _ = dec.raw_decode(html, m.end() - 1)
        except ValueError:
            continue
        if arr and isinstance(arr[0], dict) and "versionName" in arr[0]:
            if best is None or len(arr) > len(best):
                best = arr
    out = []
    for v in best or []:
        price = (v.get("priceOverview") or {}).get("price")
        if not price:
            continue
        name = v["versionName"]
        low = name.lower()
        fuel = variant_fuel(name)
        trans = "automatic" if "automatic" in low else "manual"
        out.append({"name": name, "fuel": fuel, "trans": trans, "price": int(price)})
    return out


def match_variant(variant: str, fuel: str, trans: str, versions: list):
    """Closest variant on sale today. Returns (price, matched name, quality)."""
    same = [v for v in versions if v["fuel"] == fuel and v["trans"] == trans]
    quality = "trim"
    if not same:
        same = [v for v in versions if v["fuel"] == fuel]
        quality = "fuel_only"
    if not same:
        return None, None, "no_match"
    want = trim_tokens(variant)
    scored = []
    for v in same:
        have = trim_tokens(v["name"])
        inter = len(want & have)
        if inter:
            scored.append((inter / len(want | have), -v["price"], v))
    if scored:
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        v = scored[0][2]
        return v["price"], v["name"], quality
    # No shared trim word: use the middle of the range for that fuel/gearbox.
    prices = sorted(v["price"] for v in same)
    return int(median(prices)), "median of %d variants" % len(prices), "median_" + quality


# ── car picker catalogue ──────────────────────────────────────────────────────

CATALOG_OUT = os.path.join(os.path.dirname(_DIR), "devices", "car", "catalog.json")
BRAND_NAMES = {"maruti": "Maruti Suzuki", "mg": "MG", "volkswagen": "Volkswagen"}
MODEL_NAMES = {"xuv700": "XUV700", "xuv 3xo": "XUV 3XO", "i20": "i20", "wagon r": "Wagon R",
               "grand i10 nios": "Grand i10 Nios", "alto k10": "Alto K10", "scorpio n": "Scorpio N",
               "urban cruiser hyryder": "Urban Cruiser Hyryder", "innova crysta": "Innova Crysta"}


def catalog(raw_dir: str, as_of: str = None) -> dict:
    """Brand -> model -> variants on sale today (fuel, gearbox, ex-showroom price) for the car picker.
    The model key is the name the resale model knows, so its per-model calibration applies."""
    brands = {}
    for (brand, model), page in sorted(CARWALE.items()):
        f = os.path.join(raw_dir, "cw", page.replace("/", "__") + ".html")
        if not os.path.exists(f):
            continue
        versions = parse_carwale(open(f, encoding="utf-8", errors="ignore").read())
        if not versions:
            continue
        seen, variants = set(), []
        for v in sorted(versions, key=lambda v: v["price"]):
            if v["name"] in seen:
                continue
            seen.add(v["name"])
            variants.append({"name": v["name"], "fuel": v["fuel"], "trans": v["trans"], "price": v["price"]})
        b = brands.setdefault(brand, {"name": BRAND_NAMES.get(brand, brand.title()), "models": []})
        b["models"].append({"name": MODEL_NAMES.get(model, model.title()), "key": model,
                            "source": "https://www.carwale.com/%s-cars/%s/" % tuple(page.split("/")),
                            "variants": variants})
    return {
        "as_of": as_of or date.today().isoformat(),
        "description": "Cars on sale in India today with every variant's ex-showroom price (Delhi), "
                       "from CarWale. Used by the car picker to fill in the new price, fuel and gearbox.",
        "brands": [brands[k] for k in sorted(brands, key=lambda k: brands[k]["name"])],
    }


# ── used listings ─────────────────────────────────────────────────────────────

def parse_spinny(payload: dict) -> list:
    out = []
    for r in payload.get("results", []):
        if not r.get("price") or not r.get("make_year"):
            continue
        out.append({
            "source": "spinny",
            "brand_raw": r.get("make"), "model_raw": r.get("model"),
            "variant": r.get("variant") or "",
            "year": int(r["make_year"]),
            "km_driven": int(r.get("mileage") or 0),
            "num_owners": int(r.get("no_of_owners") or 1),
            "fuel_type": norm_fuel(r.get("fuel_type")),
            "transmission": norm_trans(r.get("transmission")),
            "city_raw": r.get("city") or "",
            "rto": (r.get("rto") or "").upper().replace("-", "").replace(" ", ""),
            "asking_price": int(r["price"]),
            "url": "https://www.spinny.com" + (r.get("permanent_url") or ""),
            "listing_id": str(r.get("id")),
        })
    return out


def parse_cars24(html: str, city: str = "") -> list:
    text = html.replace('\\"', '"')
    dec = json.JSONDecoder()
    out, seen = [], set()
    for m in re.finditer(r'\{"appointmentId":"(\d+)"', text):
        try:
            card, _ = dec.raw_decode(text, m.start())
        except ValueError:
            continue
        aid = card.get("appointmentId")
        if aid in seen or not card.get("listingPrice") or not card.get("year"):
            continue
        seen.add(aid)
        odo = card.get("odometer") or {}
        trans = (card.get("transmissionType") or {}).get("value", "")
        out.append({
            "source": "cars24",
            "brand_raw": card.get("make"), "model_raw": card.get("model"),
            "variant": card.get("variant") or "",
            "year": int(card["year"]),
            "km_driven": int(odo.get("value") or 0),
            "num_owners": int(card.get("ownership") or 1),
            "fuel_type": norm_fuel(card.get("fuelType")),
            "transmission": norm_trans(trans),
            "city_raw": city,
            "rto": (card.get("cityRto") or "").upper().replace("-", "").replace(" ", ""),
            "asking_price": int(card["listingPrice"]),
            "url": "https://www.cars24.com/" + "buy-used-%s-%s-%s-cars-%s/" % (
                (card.get("make") or "").lower(),
                (card.get("model") or "").lower().replace(" ", "-"),
                card["year"], aid),
            "listing_id": str(aid),
        })
    return out


# ── fetch (network) ───────────────────────────────────────────────────────────

def _get(url: str, headers=None) -> bytes:
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read()


def fetch(raw_dir: str, spinny_pages: int = 5):
    """Download raw pages into raw_dir (politely, one request at a time)."""
    for sub in ("sp", "c24", "cw"):
        os.makedirs(os.path.join(raw_dir, sub), exist_ok=True)
    for city in SPINNY_CITIES:
        for p in range(1, spinny_pages + 1):
            url = ("https://api.spinny.com/v3/api/listing/v3/?city=%s&product_type=cars"
                   "&category=used&page=%d&size=40" % (city, p))
            body = _get(url, {"Origin": "https://www.spinny.com",
                              "Referer": "https://www.spinny.com/"})
            open(os.path.join(raw_dir, "sp", "%s_%d.json" % (city, p)), "wb").write(body)
            time.sleep(0.7)
    for city in CARS24_CITIES:
        for m in CARS24_MODELS:
            body = _get("https://www.cars24.com/buy-used-%s-cars-%s/" % (m, city))
            open(os.path.join(raw_dir, "c24", "%s__%s.html" % (city, m)), "wb").write(body)
            time.sleep(0.7)
    for page in sorted(set(CARWALE.values())):
        make, model = page.split("/")
        body = _get("https://www.carwale.com/%s-cars/%s/" % (make, model))
        open(os.path.join(raw_dir, "cw", page.replace("/", "__") + ".html"), "wb").write(body)
        time.sleep(0.5)


# ── build ─────────────────────────────────────────────────────────────────────

def build(raw_dir: str, as_of: str = None) -> dict:
    as_of = as_of or date.today().isoformat()
    y, mo = int(as_of[:4]), int(as_of[5:7])
    now = y + (mo - 0.5) / 12.0

    prices = {}
    for page in set(CARWALE.values()):
        f = os.path.join(raw_dir, "cw", page.replace("/", "__") + ".html")
        if os.path.exists(f):
            prices[page] = parse_carwale(open(f, encoding="utf-8", errors="ignore").read())

    raw = []
    for f in sorted(glob.glob(os.path.join(raw_dir, "sp", "*.json"))):
        raw += parse_spinny(json.load(open(f)))
    for f in sorted(glob.glob(os.path.join(raw_dir, "c24", "*.html"))):
        page_city = os.path.basename(f).split("__")[0]
        raw += parse_cars24(open(f, encoding="utf-8", errors="ignore").read(), page_city)

    listings, dropped, seen = [], {}, set()

    def drop(reason):
        dropped[reason] = dropped.get(reason, 0) + 1

    for r in raw:
        key = (r["source"], r["listing_id"])
        if key in seen:
            continue
        seen.add(key)
        brand, model = norm_brand(r["brand_raw"]), norm_model(r["model_raw"])
        page = CARWALE.get((brand, model))
        if not page:
            drop("model not priced new today")
            continue
        if r["fuel_type"] == "ev":
            drop("ev (model has no EV resale curve)")
            continue
        new_price, matched, quality = match_variant(
            r["variant"], r["fuel_type"], r["transmission"], prices.get(page, []))
        if not new_price:
            drop("no variant with that fuel on sale today")
            continue
        age = round(max(0.25, now - (r["year"] + 0.5)), 2)
        city = norm_city(r["city_raw"])
        # The model's NCR age limits follow the registration, not where it is listed.
        reg_city = city
        if r.get("rto"):
            reg_city = "delhi" if registered_in_ncr(r["rto"]) else (
                city if city != "delhi" else "outside ncr")
        listings.append({
            "source": r["source"], "listing_id": r["listing_id"], "url": r["url"],
            "brand": brand, "model": model, "variant": r["variant"],
            "fuel_type": r["fuel_type"], "transmission": r["transmission"],
            "year": r["year"], "age_years": age, "km_driven": r["km_driven"],
            "num_owners": r["num_owners"], "city": city,
            "rto": r.get("rto", ""), "registration_city": reg_city,
            "bs_norm": "BS6" if r["year"] >= 2020 else "BS4",
            "asking_price": r["asking_price"],
            "new_ex_showroom_today": new_price,
            "original_ex_showroom": new_price,
            "new_variant_matched": matched, "match_quality": quality,
            "new_price_source": "https://www.carwale.com/%s-cars/%s/" % tuple(page.split("/")),
        })
    return {
        "description": (
            "Real used-car listings from Spinny (API) and Cars24 (model pages), each "
            "matched to the closest variant on sale today on CarWale. "
            "original_ex_showroom is TODAY's ex-showroom price of that variant, so the "
            "backtest measures value in today's rupees (as the app's planner does)."),
        "as_of": as_of,
        "n": len(listings),
        "dropped": dropped,
        "listings": listings,
    }


def main(argv):
    if len(argv) < 2 or argv[0] not in ("fetch", "build", "catalog") or argv[1].startswith("-"):
        print(__doc__)
        return 2
    cmd, raw_dir = argv[0], argv[1]
    if cmd == "fetch":
        fetch(raw_dir)
        return 0
    if cmd == "catalog":
        data = catalog(raw_dir)
        with open(CATALOG_OUT, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, ensure_ascii=False)
        print("wrote %d models to %s" % (sum(len(b["models"]) for b in data["brands"]), CATALOG_OUT))
        return 0
    out = DEFAULT_OUT
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]
    data = build(raw_dir)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    print("wrote %d listings to %s; dropped %s" % (data["n"], out, data["dropped"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

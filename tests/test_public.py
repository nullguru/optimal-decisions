"""Public website: no shared store, stateless calculations, car picker catalogue."""
from test_api import CAR

import pytest


@pytest.fixture
def public(client, monkeypatch):
    import app as app_module
    monkeypatch.setattr(app_module, "PUBLIC_MODE", True)
    return client


def test_public_mode_hides_the_shared_store(public, temp_store):
    assert public.get("/api/devices").status_code == 404
    assert public.post("/api/devices", json=CAR).status_code == 404
    assert public.delete("/api/devices/x").status_code == 404
    assert not temp_store.exists()          # nothing written
    assert b"window.SERVER_STORE = false" in public.get("/").data


def test_local_mode_keeps_the_store(client):
    assert client.get("/api/devices").status_code == 200
    assert b"window.SERVER_STORE = true" in client.get("/").data


def test_public_mode_refuses_replacement_ids_but_takes_inline_replacement(public):
    assert public.post("/api/device/tco", json={**CAR, "replacement_id": "abc"}).status_code == 400
    rep = {"device_type": "car", "brand": "Maruti", "model": "Swift", "purchase_price": 650000}
    body = public.post("/api/device/tco", json={**CAR, "replacement": rep}).get_json()
    assert body["decision"]["replacement"]["model"] == "Swift"


def test_tco_validate_flag_checks_inputs(client):
    assert client.post("/api/device/tco", json={**CAR, "brand": "", "validate": True}).status_code == 400
    assert client.post("/api/device/tco", json={**CAR, "current_age_years": 50, "validate": True}).status_code == 400
    assert client.post("/api/device/tco", json={**CAR, "holding_years": 0}).status_code == 400
    assert client.post("/api/device/tco", json={**CAR, "validate": True}).status_code == 200


def test_catalog_lists_variants_with_prices(client):
    r = client.get("/api/catalog")
    cat = r.get_json()
    assert r.status_code == 200 and cat["as_of"]
    brands = {b["name"]: b for b in cat["brands"]}
    assert {"Maruti Suzuki", "Hyundai", "Tata", "Mahindra"} <= set(brands)
    creta = next(m for m in brands["Hyundai"]["models"] if m["name"] == "Creta")
    assert len(creta["variants"]) > 10
    for v in creta["variants"]:
        assert v["fuel"] in ("petrol", "diesel", "cng", "ev", "hybrid")
        assert v["trans"] in ("manual", "automatic")
        assert 500000 < v["price"] < 3000000
    # a picked car works in the calculator as-is
    v = creta["variants"][0]
    body = client.post("/api/device/tco", json={**CAR, "variant": v["name"], "fuel_type": v["fuel"],
                       "transmission": v["trans"], "original_ex_showroom": v["price"],
                       "purchase_price": v["price"], "validate": True})
    assert body.status_code == 200


def test_variant_fuel_reads_hybrids_correctly():
    from validation.market import variant_fuel
    assert variant_fuel("Zeta Plus 2WD Hybrid (Electric + Petrol) 1.5L Automatic (e-CVT)") == "hybrid"
    assert variant_fuel("ZX Plus Hybrid (Electric + Petrol) Automatic (e-CVT) e:HEV") == "hybrid"
    assert variant_fuel("ZXi Petrol Manual Smart Hybrid") == "petrol"
    assert variant_fuel("4x4 4WD Mild Hybrid (Electric + Diesel) 2.8L Turbo Automatic") == "diesel"
    assert variant_fuel("Long Range 45 kWh") == "ev"
    assert variant_fuel("VXi CNG Manual") == "cng"


def test_4x4_listing_matches_awd_variant():
    from validation.market import match_variant
    versions = [
        {"name": "Model S (O) 2WD Diesel 2.0L Turbo Automatic (TC)", "fuel": "diesel", "trans": "automatic", "price": 2876000},
        {"name": "Model S (O) AWD Diesel 2.0L Turbo Automatic (TC)", "fuel": "diesel", "trans": "automatic", "price": 3070000},
    ]
    price, matched, _ = match_variant("MODEL S (O) DIESEL 4X4 AT", "diesel", "automatic", versions)
    assert price == 3070000 and "AWD" in matched

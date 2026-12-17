"""HTTP API: validation, analysis, comparison."""

CAR = {"device_type": "car", "brand": "Hyundai", "model": "Creta", "purchase_price": 1200000,
       "current_age_years": 2, "fuel_type": "petrol", "monthly_km": 1200, "city": "Delhi"}


def test_add_device_validates(client):
    assert client.post("/api/devices", json={**CAR, "brand": ""}).status_code == 400
    assert client.post("/api/devices", json={**CAR, "purchase_price": 0}).status_code == 400
    assert client.post("/api/devices", json={**CAR, "current_age_years": -1}).status_code == 400
    assert client.post("/api/devices", json={**CAR, "purchase_price": "abc"}).status_code == 400
    r = client.post("/api/devices", json=CAR)
    assert r.status_code == 201
    assert r.get_json()["fields"]["purchase_price"] == 1200000


def test_analyse_stored_device_includes_decision(client):
    dev = client.post("/api/devices", json=CAR).get_json()
    r = client.post(f"/api/devices/{dev['id']}/analyse", json={"holding_years": 5})
    body = r.get_json()
    assert r.status_code == 200
    assert body["decision"]["verdict"] in ("keep", "replace_now")
    assert body["device"]["km_estimated"] is True
    # cached for the dashboard
    cached = client.get(f"/api/devices/{dev['id']}").get_json()["analysis_cache"]
    assert cached["result"]["optimal_hold_year"] == body["optimal_hold_year"]


def test_new_device_has_no_keep_or_replace(client):
    body = client.post("/api/device/tco", json={**CAR, "current_age_years": 0}).get_json()
    assert body["decision"] is None


def test_tco_with_saved_replacement(client):
    swift = client.post("/api/devices", json={**CAR, "brand": "Maruti", "model": "Swift",
                                              "purchase_price": 650000, "current_age_years": 0}).get_json()
    body = client.post("/api/device/tco", json={**CAR, "replacement_id": swift["id"]}).get_json()
    assert body["decision"]["replacement"]["model"] == "Swift"
    assert body["decision"]["replacement"]["is_default"] is False


def test_resale_endpoint_estimates_km(client):
    body = client.post("/api/resale", json=CAR).get_json()
    assert body["km_estimated"] is True
    assert body["factors"]["km_adjustment"] < 1.1


def test_compare_uses_keep_or_replace(client):
    payload = {"current": {**CAR, "current_age_years": 11, "fuel_type": "diesel"},
               "replacement": {**CAR, "current_age_years": 0}}
    body = client.post("/api/device/compare", json=payload).get_json()
    assert body["decision"]["verdict"] == "replace_now"
    assert "Switch now" in body["recommendation"]


def test_bad_device_type_is_400(client):
    assert client.post("/api/device/tco", json={**CAR, "device_type": "boat"}).status_code == 400


def test_installable_app_files(client):
    """The page links a manifest, and the service worker and its cached files are served."""
    page = client.get("/").get_data(as_text=True)
    assert 'rel="manifest"' in page and "/static/vendor/chart.umd.min.js?v=" in page
    assert "cdn.jsdelivr.net" not in page            # no CDN needed (works offline)

    m = client.get("/manifest.webmanifest")
    assert m.status_code == 200 and m.mimetype == "application/manifest+json"
    manifest = m.get_json(force=True)
    assert manifest["display"] == "standalone"
    for icon in manifest["icons"]:
        assert client.get(icon["src"]).status_code == 200

    sw = client.get("/sw.js")
    assert sw.status_code == 200 and sw.mimetype == "application/javascript"
    body = sw.get_data(as_text=True)
    assert "__VERSION__" not in body
    # every file the service worker pre-caches must exist
    import re
    for path in re.findall(r'"(/[^"]*)"', body.split("const SHELL = [")[1].split("];")[0]):
        assert client.get(path).status_code == 200, path

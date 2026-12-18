"""Loaded in the browser by beta/boot.js: runs the Flask routes of dashboard/app.py with the shim."""
import json
import os
import sys

os.environ["PUBLIC_MODE"] = "1"
import flask_shim
sys.modules["flask"] = flask_shim

import app as _app  # noqa: E402  (dashboard/app.py)


def call(method, path, body_json):
    body = json.loads(body_json) if body_json else None
    try:
        status, data = _app.app.dispatch(method, path, body)
    except Exception as e:  # a bug shouldn't freeze the page
        status, data = 500, {"error": "%s: %s" % (type(e).__name__, e)}
    return json.dumps({"status": status, "data": data}, default=str)

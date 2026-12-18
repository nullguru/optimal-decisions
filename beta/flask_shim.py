"""
A tiny stand-in for Flask, for the in-browser beta (Pyodide has no Flask).

It supports exactly what dashboard/app.py uses: @app.route / @app.before_request, request.json /
get_json / args / path, jsonify, Response and (unused in the browser) render_template and
send_from_directory. `dispatch(method, path, body)` runs a route and returns (status, data).
"""
import json
import re
from urllib.parse import urlsplit, parse_qsl


class _Request:
    def __init__(self):
        self.path, self.method, self.args, self._body = "/", "GET", {}, None

    @property
    def json(self):
        return self._body

    def get_json(self, silent=False):
        return self._body


request = _Request()


class Response:
    def __init__(self, body="", status=200, mimetype="text/plain"):
        self.body, self.status, self.mimetype, self.headers = body, status, mimetype, {}

    def data(self):
        if self.mimetype == "application/json":
            return json.loads(self.body) if isinstance(self.body, str) else self.body
        return self.body


def jsonify(obj=None, **kw):
    return Response(obj if obj is not None else kw, mimetype="application/json")


def render_template(*a, **kw):
    return Response("", 404)


def send_from_directory(*a, **kw):
    return Response("", 404)


class Flask:
    def __init__(self, name):
        self.routes, self.before, self.config = [], [], {}

    def route(self, rule, methods=("GET",)):
        names = re.findall(r"<(?:\w+:)?(\w+)>", rule)
        pattern = re.compile("^" + re.sub(r"<(?:\w+:)?\w+>", r"([^/]+)", rule) + "$")

        def deco(fn):
            self.routes.append((pattern, names, set(methods), fn))
            return fn
        return deco

    def before_request(self, fn):
        self.before.append(fn)
        return fn

    def run(self, *a, **kw):
        pass

    def dispatch(self, method, path, body=None):
        parts = urlsplit(path)
        request.path, request.method = parts.path, method
        request.args = dict(parse_qsl(parts.query))
        request._body = body
        out = None
        for fn in self.before:
            out = fn()
            if out is not None:
                break
        if out is None:
            for pattern, names, methods, fn in self.routes:
                m = pattern.match(parts.path)
                if m and method in methods:
                    out = fn(**dict(zip(names, m.groups())))
                    break
            else:
                return 404, {"error": "Not found"}
        status = 200
        if isinstance(out, tuple):
            out, status = out[0], out[1]
        if isinstance(out, Response):
            return (status if status != 200 else out.status), out.data()
        return status, out

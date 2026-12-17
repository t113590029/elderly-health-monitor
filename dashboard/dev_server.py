"""Development-only server: serves the dashboard and forwards /api/* to the
real backend, the same way nginx does on the VM, but without HTTPS.

    # terminal 1: backend (see backend/README.md), with FLASK_COOKIE_SECURE=0
    # terminal 2:
    pip install flask
    python dashboard/dev_server.py         -> open http://127.0.0.1:8000

Never deploy this; on the VM nginx serves the page over HTTPS
(deploy/nginx/elderly-health.conf).
"""
import os
import urllib.error
import urllib.request
from pathlib import Path

from flask import Flask, Response, request, send_from_directory

STATIC = Path(__file__).parent / "static"
BACKEND = os.getenv("BACKEND_URL", "http://127.0.0.1:5000")
HOP_BY_HOP = {"connection", "keep-alive", "transfer-encoding", "content-encoding",
              "content-length", "host", "upgrade"}

app = Flask(__name__)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


opener = urllib.request.build_opener(NoRedirect)


@app.route("/")
def index():
    return send_from_directory(STATIC, "index.html")


@app.route("/login")
def login_page():
    return send_from_directory(STATIC, "login.html")


@app.route("/api/<path:path>", methods=["GET", "POST", "PUT", "DELETE"])
def proxy(path):
    url = f"{BACKEND}/api/{path}"
    if request.query_string:
        url += "?" + request.query_string.decode()
    headers = {k: v for k, v in request.headers if k.lower() not in HOP_BY_HOP}
    req = urllib.request.Request(url, data=request.get_data() or None,
                                 headers=headers, method=request.method)
    try:
        resp = opener.open(req, timeout=10)
    except urllib.error.HTTPError as e:
        resp = e
    except urllib.error.URLError:
        return {"error": "Backend not reachable."}, 502
    out = Response(resp.read(), status=resp.status)
    for k, v in resp.headers.items():
        if k.lower() not in HOP_BY_HOP:
            out.headers.add(k, v)  # add() keeps multiple Set-Cookie headers
    return out


@app.route("/<path:name>")
def static_file(name):
    return send_from_directory(STATIC, name)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000)

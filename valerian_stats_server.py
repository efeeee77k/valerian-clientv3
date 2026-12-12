"""
Valerian Client stats server (anonymous counter).

What it stores: a random install id (uuid), the time it was first seen and the time it was last seen.
What it does NOT store: IP addresses, names, minecraft accounts, server addresses.

Run it on any host that has Python 3:
    python3 valerian_stats_server.py            (listens on port 8080, or $PORT)
It also works as a WSGI app (PythonAnywhere, gunicorn): the callable is `application`.

Endpoints:
    POST /ping    body {"id": "<uuid>", "v": "1.0.0"}  ->  {"online": N, "total": M}
    GET  /stats                                          ->  {"online": N, "total": M}
online = installs that pinged in the last 150 seconds, total = every install ever seen.
"""
import json, os, re, sqlite3, time
from wsgiref.simple_server import make_server, WSGIRequestHandler

DB_PATH = os.environ.get("VALERIAN_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "stats.db"))
ONLINE_WINDOW = 150
ID_RE = re.compile(r"^[0-9a-fA-F-]{36}$")


def db():
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.execute("CREATE TABLE IF NOT EXISTS installs (id TEXT PRIMARY KEY, first_seen INTEGER, last_seen INTEGER)")
    return con


def counts(con, now):
    total = con.execute("SELECT COUNT(*) FROM installs").fetchone()[0]
    online = con.execute("SELECT COUNT(*) FROM installs WHERE last_seen >= ?", (now - ONLINE_WINDOW,)).fetchone()[0]
    return {"online": online, "total": total}


def respond(start_response, code, payload):
    body = json.dumps(payload).encode("utf-8")
    start_response(code, [("Content-Type", "application/json"), ("Content-Length", str(len(body))),
                          ("Access-Control-Allow-Origin", "*")])
    return [body]


def application(environ, start_response):
    method = environ.get("REQUEST_METHOD", "GET")
    path = environ.get("PATH_INFO", "/")
    now = int(time.time())
    try:
        if method == "POST" and path.rstrip("/") == "/ping":
            length = min(int(environ.get("CONTENT_LENGTH") or 0), 2048)
            data = json.loads(environ["wsgi.input"].read(length) or b"{}")
            ident = str(data.get("id", ""))
            if not ID_RE.match(ident):
                return respond(start_response, "400 Bad Request", {"error": "bad id"})
            con = db()
            with con:
                con.execute("INSERT INTO installs (id, first_seen, last_seen) VALUES (?, ?, ?) "
                            "ON CONFLICT(id) DO UPDATE SET last_seen = excluded.last_seen", (ident, now, now))
                result = counts(con, now)
            con.close()
            return respond(start_response, "200 OK", result)
        if method == "GET" and path.rstrip("/") in ("", "/stats"):
            con = db()
            result = counts(con, now)
            con.close()
            return respond(start_response, "200 OK", result)
        return respond(start_response, "404 Not Found", {"error": "not found"})
    except Exception:
        return respond(start_response, "500 Internal Server Error", {"error": "server error"})


class QuietHandler(WSGIRequestHandler):
    def log_message(self, *args):  # no access log, so no IP addresses end up in log files
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    print("Valerian stats server on port", port)
    make_server("0.0.0.0", port, application, handler_class=QuietHandler).serve_forever()

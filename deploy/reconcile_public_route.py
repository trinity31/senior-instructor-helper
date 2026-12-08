"""Reconcile only the authorized seniors HTTPS route; preserve shared routes.

Uses Caddy's loopback admin API with optimistic concurrency. No shared config
or credentials are written to disk/logs. Safe to rerun after a Caddy restart.
"""
import hashlib
import json
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

API = "http://127.0.0.1:2019/config/apps/http/servers/srv0/routes"
ROUTE_ID = "senior-instructor-public-v1"
HOST = "seniors.trinityai.cloud"
ROUTE = {
    "@id": ROUTE_ID,
    "match": [{"host": [HOST]}],
    "handle": [{"handler": "subroute", "routes": [
        {"match": [{"path": ["/worksheets/*/upload/"]}],
         "handle": [{"handler": "request_body", "max_size": 10485760}]},
        {"match": [{"not": [{"path": ["/worksheets/*/upload/"]}]}],
         "handle": [{"handler": "request_body", "max_size": 1048576}]},
        {"handle": [{"handler": "reverse_proxy", "upstreams": [{"dial": "127.0.0.1:8784"}],
         "headers": {"request": {"set": {"X-Forwarded-Proto": ["https"]}}}}]},
    ]}],
    "terminal": True,
}


def read_routes():
    with urlopen(API, timeout=10) as response:
        etag = response.headers.get("Etag")
        routes = json.load(response)
    if not etag or not isinstance(routes, list):
        raise RuntimeError("Cannot safely identify route collection")
    return routes, etag


def unrelated_digest(routes):
    remaining = [route for route in routes if route.get("@id") != ROUTE_ID]
    return hashlib.sha256(json.dumps(remaining, sort_keys=True).encode()).hexdigest()


def reconcile():
    for attempt in range(3):
        routes, etag = read_routes()
        owned = [(i, route) for i, route in enumerate(routes) if route.get("@id") == ROUTE_ID]
        if len(owned) > 1:
            raise RuntimeError("Duplicate owned route IDs")
        for route in routes:
            if route.get("@id") != ROUTE_ID and any(HOST in m.get("host", []) for m in route.get("match", [])):
                raise RuntimeError("Hostname already belongs to another route")
        if owned and owned[0][1] == ROUTE:
            return False
        before = unrelated_digest(routes)
        url = API + "/" + str(owned[0][0]) if owned else API
        method = "PATCH" if owned else "POST"
        request = Request(url, data=json.dumps(ROUTE).encode(), method=method,
                          headers={"Content-Type": "application/json", "If-Match": etag})
        try:
            with urlopen(request, timeout=30) as response:
                response.read()
        except HTTPError as exc:
            if exc.code == 412 and attempt < 2:
                continue
            raise RuntimeError("Route registration failed with HTTP " + str(exc.code)) from None
        after, _ = read_routes()
        if [r for r in after if r.get("@id") == ROUTE_ID] != [ROUTE]:
            raise RuntimeError("Owned route readback mismatch")
        if unrelated_digest(after) != before:
            raise RuntimeError("Concurrent shared route change; inspect before reporting success")
        print("Owned HTTPS route registered; exact readback passed; unrelated routes unchanged")
        return True
    raise RuntimeError("Concurrent changes exhausted retries")


if __name__ == "__main__":
    try:
        reconcile()
    except Exception as exc:
        print("Route reconciliation failed: " + type(exc).__name__, file=sys.stderr)
        raise SystemExit(1) from None

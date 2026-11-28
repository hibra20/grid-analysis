"""Restrict the dashboard to local connections and browser origins."""

from ipaddress import ip_address
from urllib.parse import urlsplit

from starlette.responses import JSONResponse


LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def local_address(value):
    if value == "localhost":
        return True
    try:
        return ip_address(value).is_loopback
    except ValueError:
        return False


def local_origin(value):
    try:
        url = urlsplit(value)
        url.port  # Malformed ports are not browser origins.
        return (url.scheme in {"http", "https"} and url.hostname in LOOPBACK_HOSTS
                and not url.username and not url.password and not url.path and not url.query and not url.fragment)
    except ValueError:
        return False


class LocalOnlyMiddleware:
    """Reject remote peers, DNS rebinding and browser requests from foreign sites."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers", []))
        peer = scope.get("client")
        host = headers.get(b"host", b"").decode("latin-1")
        try:
            host_url = urlsplit("http://" + host)
            valid_host = (host_url.hostname in LOOPBACK_HOSTS and not host_url.username
                          and not host_url.password and not host_url.path and not host_url.query and not host_url.fragment)
            host_url.port  # Reject malformed ports as well as malformed IPv6 hosts.
        except ValueError:
            valid_host = False
        local_peer = peer and local_address(peer[0])
        origin = headers.get(b"origin")
        foreign_origin = origin is not None and not local_origin(origin.decode("latin-1"))
        cross_site = headers.get(b"sec-fetch-site") == b"cross-site"
        if not valid_host or not local_peer or foreign_origin or cross_site:
            response = JSONResponse({"detail": "This dashboard accepts local requests only."}, status_code=403)
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)

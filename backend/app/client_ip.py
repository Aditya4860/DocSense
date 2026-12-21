"""The address a request came from, for the rate limit and the access log.

Behind Cloudflare (as on Render), X-Forwarded-For keeps whatever the client sent in front of
the real address, so set CLIENT_IP_HEADER=CF-Connecting-IP there: Cloudflare overwrites that
header with the address it saw. Leave it empty anywhere a client could set the header itself;
the address is then the connection's, as uvicorn reports it (see FORWARDED_ALLOW_IPS).
"""

from starlette.types import Scope

from app.config import get_settings


def client_address(scope: Scope) -> str | None:
    header = get_settings().client_ip_header.lower().encode("latin-1")
    if header:
        for name, value in scope.get("headers", []):
            if name == header and value.strip():
                return str(value.decode("latin-1").strip())
    client = scope.get("client")
    return str(client[0]) if client else None

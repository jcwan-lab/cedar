"""Common boundary for loopback-only MCP and authorization routes."""

import re

from starlette.requests import Request
from starlette.responses import Response

_LOCAL_HOST = re.compile(r"(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?")


def local_rejection(request: Request, resource: str | None) -> Response | None:
    headers = request.headers
    if not request.client or request.client.host not in {"127.0.0.1", "::1"}:
        return Response(status_code=403)
    if any(key == "forwarded" or key.startswith("x-forwarded-") for key in headers):
        return Response(status_code=403)
    hosts = headers.getlist("host")
    if len(hosts) != 1 or not _LOCAL_HOST.fullmatch(hosts[0]):
        return Response(status_code=421)
    origins = headers.getlist("origin")
    if origins and origins != [f"{request.url.scheme}://{hosts[0]}"]:
        return Response(status_code=403)
    if resource and f"{request.url.scheme}://{hosts[0]}/mcp" != resource:
        return Response(status_code=421)
    return None

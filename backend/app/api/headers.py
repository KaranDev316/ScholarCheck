"""Security and caching headers added to every HTTP response.

The site loads only its own scripts, styles, fonts and API, so the content
security policy allows ``'self'`` and nothing else. Swagger UI at
``/api/docs`` pulls its assets from a CDN, so the policy is not sent there.
Vite gives built assets content-hashed names, so ``/assets/*`` can be cached
for a year while ``index.html`` is always revalidated and a new release is
picked up on the next visit.
"""

CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:",
        "font-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)

BASE_HEADERS = (
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"x-frame-options", b"DENY"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), interest-cohort=()"),
)

IMMUTABLE = b"public, max-age=31536000, immutable"
REVALIDATE = b"no-cache"
DOC_PATHS = ("/api/docs", "/api/openapi.json")


def _cache_control(path: str) -> bytes | None:
    if path.startswith("/api/v1/operations"):
        return b"no-store"
    if path.startswith("/assets/"):
        return IMMUTABLE
    if path.startswith("/fonts/"):
        return b"public, max-age=2592000"
    if path in ("/", "/index.html"):
        return REVALIDATE
    return None


class SecurityHeaders:
    """Pure ASGI middleware, so streaming responses are not buffered."""

    def __init__(self, app, *, production: bool = False):
        self.app = app
        self.production = production

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                present = {name.lower() for name, _ in headers}
                extra = list(BASE_HEADERS)
                if not path.startswith(DOC_PATHS):
                    extra.append((b"content-security-policy", CONTENT_SECURITY_POLICY.encode()))
                if self.production:
                    extra.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))
                cache = _cache_control(path)
                if cache and message.get("status", 200) < 400:
                    extra.append((b"cache-control", cache))
                headers.extend((name, value) for name, value in extra if name not in present)
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)

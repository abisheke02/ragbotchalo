"""
Security middleware - rate limiting + security headers.

Rate Limits:
  - Chat endpoints: 30 requests/minute per IP
  - Admin endpoints: 60 requests/minute per IP
  - Health/static: unlimited

Security Headers:
  - Content-Security-Policy
  - X-Content-Type-Options
  - X-Frame-Options
  - X-XSS-Protection
  - Strict-Transport-Security (production)
  - Referrer-Policy
"""
import time
from collections import defaultdict
from fastapi import Request, HTTPException
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware


# --- Rate Limiter ---

class RateLimiter:
    """Simple in-memory rate limiter (per-IP, sliding window)."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: dict[str, list[float]] = defaultdict(list)

    def is_allowed(self, client_ip: str) -> bool:
        """Check if request is allowed. Returns False if rate exceeded."""
        now = time.time()
        window_start = now - self.window_seconds

        # Clean old entries
        self._requests[client_ip] = [
            t for t in self._requests[client_ip] if t > window_start
        ]

        # Check limit
        if len(self._requests[client_ip]) >= self.max_requests:
            return False

        # Record this request
        self._requests[client_ip].append(now)
        return True

    def get_remaining(self, client_ip: str) -> int:
        """Get remaining requests in current window."""
        now = time.time()
        window_start = now - self.window_seconds
        current = len([t for t in self._requests.get(client_ip, []) if t > window_start])
        return max(0, self.max_requests - current)

    def cleanup(self):
        """Remove stale entries (call periodically)."""
        now = time.time()
        stale_keys = []
        for ip, timestamps in self._requests.items():
            if not timestamps or timestamps[-1] < now - self.window_seconds * 2:
                stale_keys.append(ip)
        for key in stale_keys:
            del self._requests[key]


# Global rate limiters
chat_limiter = RateLimiter(max_requests=30, window_seconds=60)
admin_limiter = RateLimiter(max_requests=60, window_seconds=60)


def check_rate_limit(request: Request):
    """FastAPI dependency - checks rate limit for chat endpoints."""
    client_ip = _get_client_ip(request)
    if not chat_limiter.is_allowed(client_ip):
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please wait a moment before asking another question."
        )


def check_admin_rate_limit(request: Request):
    """FastAPI dependency - checks rate limit for admin endpoints."""
    client_ip = _get_client_ip(request)
    if not admin_limiter.is_allowed(client_ip):
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded. Please try again shortly."
        )


def _get_client_ip(request: Request) -> str:
    """Extract real client IP (handles proxy headers)."""
    # Check X-Forwarded-For (behind reverse proxy)
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    # Check X-Real-IP
    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip
    # Fallback to direct client
    return request.client.host if request.client else "unknown"


# --- Security Headers Middleware ---

class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Adds security headers to all responses."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)

        # Prevent MIME sniffing
        response.headers["X-Content-Type-Options"] = "nosniff"

        # Prevent clickjacking
        response.headers["X-Frame-Options"] = "DENY"

        # XSS protection (legacy browsers)
        response.headers["X-XSS-Protection"] = "1; mode=block"

        # Referrer policy
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        # Content Security Policy
        # Skip CSP for Swagger docs (needs CDN scripts)
        path = request.url.path
        if path in ("/docs", "/redoc", "/openapi.json"):
            pass  # No CSP for API docs
        else:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; "
                "connect-src 'self' http://localhost:* https://chaloschools.in; "
                "frame-ancestors 'none';"
            )

        # HSTS (only in production - when not localhost)
        if "localhost" not in str(request.url):
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )

        # Prevent caching of API responses
        if request.url.path.startswith("/chat") or request.url.path.startswith("/admin"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
            response.headers["Pragma"] = "no-cache"

        return response

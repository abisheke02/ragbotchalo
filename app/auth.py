"""
JWT Authentication - validates tokens issued by Chalo Schools ERP.

Token claims expected:
  - school_id: str (e.g., "SCH001")
  - class: str (e.g., "10")
  - section: str (e.g., "A")
  - branch: str (e.g., "Main Campus")
  - student_name: str (e.g., "Rahul Kumar")
  - student_id: str (e.g., "STU20260042")

No 'role' field - this chatbot is parent-app only.
"""
import time
import hmac
import hashlib
import json
import base64
from dataclasses import dataclass
from fastapi import Request, HTTPException
from app.config import API_KEY, JWT_SECRET, JWT_ALGORITHM


@dataclass
class TokenClaims:
    """Decoded JWT claims for the current user."""
    school_id: str
    student_class: str  # 'class' is reserved in Python
    section: str
    branch: str
    student_name: str
    student_id: str


def _base64url_decode(data: str) -> bytes:
    """Decode base64url without padding."""
    padding = 4 - len(data) % 4
    if padding != 4:
        data += "=" * padding
    return base64.urlsafe_b64decode(data)


def decode_jwt(token: str) -> dict:
    """
    Decode and verify a JWT token (HS256).
    Returns payload dict if valid, raises HTTPException if not.
    """
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Invalid token format")

        header_b64, payload_b64, signature_b64 = parts

        # Verify signature (HS256)
        signing_input = f"{header_b64}.{payload_b64}".encode()
        expected_sig = hmac.new(
            JWT_SECRET.encode(),
            signing_input,
            hashlib.sha256
        ).digest()
        actual_sig = _base64url_decode(signature_b64)

        if not hmac.compare_digest(expected_sig, actual_sig):
            raise ValueError("Invalid signature")

        # Decode payload
        payload = json.loads(_base64url_decode(payload_b64))

        # Check expiration
        exp = payload.get("exp")
        if exp and time.time() > exp:
            raise ValueError("Token expired")

        return payload

    except (ValueError, json.JSONDecodeError, KeyError) as e:
        raise HTTPException(
            status_code=401,
            detail=f"Invalid or expired token: {str(e)}"
        )


def extract_claims(payload: dict) -> TokenClaims:
    """Extract required claims from JWT payload."""
    try:
        return TokenClaims(
            school_id=payload["school_id"],
            student_class=str(payload.get("class", "")),
            section=str(payload.get("section", "")),
            branch=str(payload.get("branch", "")),
            student_name=str(payload.get("student_name", "")),
            student_id=str(payload.get("student_id", "")),
        )
    except KeyError as e:
        raise HTTPException(
            status_code=401,
            detail=f"Missing required claim in token: {e}"
        )


def get_current_user(request: Request) -> TokenClaims:
    """
    FastAPI dependency - extracts and validates JWT from request.

    Supports two auth methods (checked in order):
    1. Authorization: Bearer <token> (header) - production
    2. X-API-Key: <key> (header) - dev/testing fallback

    In dev mode (X-API-Key), returns a mock TokenClaims using
    the school_id and metadata from the request body.
    """
    # Method 1: Bearer token (production)
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:]
        payload = decode_jwt(token)
        return extract_claims(payload)

    # Method 2: API key fallback (dev/testing only)
    api_key = request.headers.get("X-API-Key", "")
    if api_key and api_key == API_KEY:
        # In dev mode, we trust the request body for claims
        # This allows testing via demo HTML / curl without a real JWT
        return None  # Signals dev mode - caller handles fallback

    raise HTTPException(
        status_code=401,
        detail="Missing or invalid authentication. Provide 'Authorization: Bearer <token>' header."
    )

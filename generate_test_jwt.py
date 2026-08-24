"""
Dev helper: signs a test JWT using this project's real JWT_SECRET, so the
chat.html/widget frontend can be tested locally without a real ERP login.
Mirrors the exact HS256 construction app/auth.py's decode_jwt() verifies.

Usage:
    python generate_test_jwt.py
    python generate_test_jwt.py --school_id SCH001 --class 5 --student_id STU_TEST_1

Prints a ready-to-open chat.html URL.
"""
import argparse
import base64
import hashlib
import hmac
import json
import time

from app.config import JWT_SECRET


def _base64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def sign_jwt(payload: dict) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    header_b64 = _base64url_encode(json.dumps(header, separators=(",", ":")).encode())
    payload_b64 = _base64url_encode(json.dumps(payload, separators=(",", ":")).encode())
    signing_input = f"{header_b64}.{payload_b64}".encode()
    signature = hmac.new(JWT_SECRET.encode(), signing_input, hashlib.sha256).digest()
    signature_b64 = _base64url_encode(signature)
    return f"{header_b64}.{payload_b64}.{signature_b64}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--school_id", default="SCH001")
    parser.add_argument("--class", dest="student_class", default="5")
    parser.add_argument("--section", default="A")
    parser.add_argument("--branch", default="")
    parser.add_argument("--student_name", default="Test Parent")
    parser.add_argument("--student_id", default="STU_TEST_1")
    parser.add_argument("--valid_hours", type=int, default=24, help="Token validity window")
    parser.add_argument("--host", default="http://localhost:8001", help="Where the API/frontend is served")
    args = parser.parse_args()

    payload = {
        "school_id": args.school_id,
        "class": args.student_class,
        "section": args.section,
        "branch": args.branch,
        "student_name": args.student_name,
        "student_id": args.student_id,
        "exp": int(time.time()) + args.valid_hours * 3600,
    }

    token = sign_jwt(payload)

    print(f"Token (valid {args.valid_hours}h):\n{token}\n")
    print(f"Chat page URL:\n{args.host}/static/chat.html?school_id={args.school_id}&token={token}\n")
    print(f"curl header:\n-H \"Authorization: Bearer {token}\"")


if __name__ == "__main__":
    main()

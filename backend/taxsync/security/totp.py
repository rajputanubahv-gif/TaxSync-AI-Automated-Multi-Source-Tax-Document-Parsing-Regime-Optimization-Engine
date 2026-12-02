"""2-step login with an authenticator app (TOTP, RFC 6238): Google Authenticator, Microsoft Authenticator, ...

The secret is stored encrypted; a code is accepted once (the 30-second step is remembered, so a code
seen over someone's shoulder cannot be replayed). Recovery codes are kept only as HMAC hashes.
"""
import base64
import hashlib
import hmac
import io
import secrets
import time

import pyotp
import qrcode
import qrcode.image.svg

import config

ISSUER = "TaxSync AI"
STEP = 30


def new_secret():
    return pyotp.random_base32()


def provisioning_uri(secret, email):
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=ISSUER)


def qr_data_uri(uri):
    img = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage, box_size=12, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode()


def matching_step(secret, code, last_step=None, now=None):
    """-> the time step the 6-digit code belongs to (one step of clock drift allowed either way), or None.
    A step at or before last_step is refused: every code works only once."""
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    if len(code) != 6:
        return None
    totp = pyotp.TOTP(secret)
    now = int(now if now is not None else time.time())
    for off in (0, -1, 1):
        step = now // STEP + off
        if hmac.compare_digest(totp.at(step * STEP), code) and (last_step is None or step > last_step):
            return step
    return None


def _hash(code):
    norm = code.replace("-", "").replace(" ", "").upper()
    return hmac.new(config.SECRET_KEY.encode(), norm.encode(), hashlib.sha256).hexdigest()


def new_recovery_codes(n=8):
    """-> (codes to show the user once, hashes to store)"""
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"                # no 0/O, 1/I/L confusion
    codes = ["-".join("".join(secrets.choice(alphabet) for _ in range(5)) for _ in range(2)) for _ in range(n)]
    return codes, [_hash(c) for c in codes]


def use_recovery_code(hashes, code):
    """-> remaining hashes if the code matched (it is used up), else None"""
    h = _hash(str(code or ""))
    for i, stored in enumerate(hashes or []):
        if hmac.compare_digest(stored, h):
            return hashes[:i] + hashes[i + 1:]
    return None

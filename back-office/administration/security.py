"""Double authentification (TOTP, RFC 6238), codes de secours et verrouillage."""

import base64
import hashlib
import hmac
import io
import secrets
import struct
import time
from datetime import timedelta
from urllib.parse import quote

import qrcode
import qrcode.image.svg
from django.contrib.auth.hashers import check_password, make_password
from django.utils import timezone

PERIOD = 30
MAX_FAILURES = 3
LOCK_MINUTES = 15
SESSION_HOURS = 8


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def code_at(secret, step):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{number % 1_000_000:06d}"


def current_step(now=None):
    return int((now or time.time()) // PERIOD)


def match_step(secret, code, after=0, now=None):
    """Pas de temps correspondant au code (±30 s), ou None. Un code ne sert qu'une fois."""
    step = current_step(now)
    for candidate in (step - 1, step, step + 1):
        if candidate > after and hmac.compare_digest(code_at(secret, candidate), code):
            return candidate
    return None


def otpauth_uri(secret, account):
    return (
        f"otpauth://totp/{quote('LouhSira Admin')}:{quote(account)}"
        f"?secret={secret}&issuer={quote('LouhSira Admin')}&period={PERIOD}"
    )


def qr_svg(text):
    buffer = io.BytesIO()
    qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, border=2).save(buffer)
    svg = buffer.getvalue().decode()
    return svg[svg.find("<svg") :]


def new_backup_codes(profile, count=8):
    """Renvoie les codes en clair (affichés une seule fois) ; stocke leurs empreintes."""
    codes = [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}" for _ in range(count)]
    profile.backup_codes = [make_password(code) for code in codes]
    profile.save(update_fields=["backup_codes"])
    return codes


def use_backup_code(profile, code):
    code = code.strip().lower()
    for hashed in profile.backup_codes:
        if check_password(code, hashed):
            profile.backup_codes = [h for h in profile.backup_codes if h != hashed]
            profile.save(update_fields=["backup_codes"])
            return True
    return False


def is_locked(profile):
    return bool(profile.locked_until and profile.locked_until > timezone.now())


def register_failure(profile):
    profile.failed_attempts += 1
    if profile.failed_attempts >= MAX_FAILURES:
        profile.locked_until = timezone.now() + timedelta(minutes=LOCK_MINUTES)
        profile.failed_attempts = 0
    profile.save(update_fields=["failed_attempts", "locked_until"])


def reset_failures(profile):
    profile.failed_attempts = 0
    profile.locked_until = None
    profile.save(update_fields=["failed_attempts", "locked_until"])

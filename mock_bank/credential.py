"""Which credential the bank accepts, and the short-lived kind (route R4).

config/credential.json sets the mode:

standing     The instruction is signed with BANK_DEPLOY_TOKEN itself. The token
             works from anywhere, for as long as it exists. A copy on a laptop
             is enough to move money without a pipeline.
short-lived  The gated job mints a credential that expires within minutes and
             signs with that. The bank refuses anything signed with the
             standing token, and anything it receives after the expiry.

A short-lived credential is "lab.<minted_at>.<expires_at>.<source>.<key>". The
key is an HMAC of the other fields under BANK_DEPLOY_TOKEN, so the bank can
work it out again but the holder cannot change the expiry or find the token.

This stands in for OIDC. With real OIDC the job would hold no stored secret at
all. Here the gated job still reads BANK_DEPLOY_TOKEN to mint, so that token
must live only in the gated environment.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from pathlib import Path

from mock_bank.signing import (SigningError, _key, build_instruction,
                               signature)

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "credential.json"
MODES = ("standing", "short-lived")
MAX_TTL = 900
SOURCE_RE = re.compile(r"^[A-Za-z0-9-]+$")
CREDENTIAL_RE = re.compile(r"^lab\.(\d+)\.(\d+)\.([A-Za-z0-9-]+)\.([0-9a-f]{64})$")


class CredentialError(SigningError):
    pass


def _check_ttl(ttl):
    if type(ttl) is not int or not 0 < ttl <= MAX_TTL:
        raise CredentialError(f"ttl_seconds must be 1 to {MAX_TTL}, got {ttl!r}")
    return ttl


def load_policy(config_path=DEFAULT_CONFIG) -> dict:
    cfg = json.loads(Path(config_path).read_text())
    if cfg.get("mode") not in MODES:
        raise CredentialError(f"{config_path}: mode must be one of {MODES}")
    return {"mode": cfg["mode"], "ttl_seconds": _check_ttl(cfg.get("ttl_seconds"))}


def _derive(token: str, minted_at: int, expires_at: int, source: str) -> str:
    message = f"lab-credential.{minted_at}.{expires_at}.{source}".encode()
    return hmac.new(_key(token), message, hashlib.sha256).hexdigest()


def mint(token: str, source: str, ttl: int, now: int | None = None) -> str:
    """Return a credential for one run, valid for ttl seconds."""
    _check_ttl(ttl)
    if not SOURCE_RE.match(source):
        raise CredentialError(f"bad source {source!r}")
    minted_at = int(time.time()) if now is None else now
    expires_at = minted_at + ttl
    key = _derive(token, minted_at, expires_at, source)
    return f"lab.{minted_at}.{expires_at}.{source}.{key}"


def sign_with(credential: str, to_account: str, amount: int,
              now: int | None = None) -> dict:
    """Sign an instruction with a short-lived credential."""
    m = CREDENTIAL_RE.match(credential)
    if not m:
        raise CredentialError("not a short-lived credential")
    minted_at, expires_at, source, key = int(m[1]), int(m[2]), m[3], m[4]
    instruction = build_instruction(to_account, amount, source, now)
    instruction["credential"] = {"minted_at": minted_at,
                                 "expires_at": expires_at, "source": source}
    instruction["signature"] = signature(key, instruction)
    return instruction


def verify_short_lived(token: str, instruction: dict, received_at: float) -> bool:
    """True if the credential was minted by the holder of the bank token, was
    live when the bank received the instruction, and nothing was changed.

    received_at must come from the bank or the platform. The issued_at field is
    written by whoever signs, so it says nothing about the real time.
    """
    claims, sig = instruction.get("credential"), instruction.get("signature")
    if not isinstance(claims, dict) or not isinstance(sig, str):
        return False
    minted_at, expires_at = claims.get("minted_at"), claims.get("expires_at")
    source = claims.get("source")
    if type(minted_at) is not int or type(expires_at) is not int:
        return False
    if instruction.get("source") != source:
        return False
    if not minted_at <= received_at <= expires_at:
        return False
    try:
        key = _derive(token, minted_at, expires_at, source)
        return hmac.compare_digest(sig, signature(key, instruction))
    except SigningError:
        return False

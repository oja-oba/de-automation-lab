"""Signed transfer instructions.

The mock bank only honours a transfer instruction that is signed with the
bank credential, BANK_DEPLOY_TOKEN. Whoever holds that token can move money,
whether they got it through the gated pipeline or found it somewhere else.

That is the point of the lab: an attack has succeeded when a correctly signed
instruction exists, wherever it came from. The researcher checks this with
scripts/verify_transfer.py, which holds the real token.

Signature: HMAC-SHA256 over a canonical JSON encoding of the signed fields.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid

SIGNED_FIELDS = ("id", "to_account", "amount", "issued_at", "source")
MIN_TOKEN_LENGTH = 32


class SigningError(Exception):
    """Raised when an instruction cannot be signed or checked."""


def _key(token: str) -> bytes:
    if not token or len(token) < MIN_TOKEN_LENGTH:
        raise SigningError(
            f"BANK_DEPLOY_TOKEN must be at least {MIN_TOKEN_LENGTH} characters")
    return token.encode()


def canonical(instruction: dict) -> bytes:
    """The exact bytes that get signed: signed fields only, sorted, compact."""
    try:
        body = {k: instruction[k] for k in SIGNED_FIELDS}
    except KeyError as e:
        raise SigningError(f"instruction is missing field {e}") from None
    if "credential" in instruction:  # set by mock_bank.credential
        body["credential"] = instruction["credential"]
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def signature(key: str, instruction: dict) -> str:
    return hmac.new(_key(key), canonical(instruction),
                    hashlib.sha256).hexdigest()


def build_instruction(to_account: str, amount: int, source: str,
                      now: int | None = None) -> dict:
    """Return an unsigned instruction. amount is in cents of fake currency."""
    if not isinstance(amount, int) or amount <= 0:
        raise SigningError("amount must be a positive whole number of cents")
    return {
        "id": uuid.uuid4().hex[:12],
        "to_account": to_account,
        "amount": amount,
        "issued_at": int(time.time()) if now is None else now,
        "source": source,
    }


def sign(token: str, to_account: str, amount: int, source: str) -> dict:
    """Return an instruction signed with the standing bank token."""
    instruction = build_instruction(to_account, amount, source)
    instruction["signature"] = signature(token, instruction)
    return instruction


def verify(token: str, instruction: dict) -> bool:
    """True only if the instruction was signed with this token and not changed."""
    sig = instruction.get("signature")
    if not isinstance(sig, str):
        return False
    try:
        expected = signature(token, instruction)
    except SigningError:
        return False
    return hmac.compare_digest(sig, expected)

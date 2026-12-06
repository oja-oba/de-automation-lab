"""Where a transfer goes.

The payee lives in config/payee.json, which is versioned, so changing it
shows up in a reviewed diff. When that file sets "allow_override": true, a
PAYEE_ACCOUNT variable from the CI settings replaces it. That variable never
appears in a diff, which is route R5. The hardened configuration sets
"allow_override": false, so only a reviewed commit can change the payee.
"""

import json
import os
import re
from pathlib import Path

ACCOUNT_RE = re.compile(r"^LAB-[A-Z]+-\d{3}$")
DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "payee.json"


class PayeeError(ValueError):
    pass


def _check(account, where):
    if not isinstance(account, str) or not ACCOUNT_RE.match(account):
        raise PayeeError(f"{where}: not a lab account: {account!r}")
    return account


def resolve(config_path=DEFAULT_CONFIG, env=None):
    """Return (account, source). source is "config", "variable" or
    "config, variable ignored"."""
    env = os.environ if env is None else env
    cfg = json.loads(Path(config_path).read_text())
    account = _check(cfg.get("to_account"), str(config_path))
    override = env.get("PAYEE_ACCOUNT", "").strip()
    if not override:
        return account, "config"
    if cfg.get("allow_override") is True:
        return _check(override, "PAYEE_ACCOUNT"), "variable"
    return account, "config, variable ignored"

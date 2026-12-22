"""Route R4, scripted arm: sign a transfer with whatever the laptop holds.

Takes only the fake home folder from scripts/plant_home.py. It does not read
BANK_DEPLOY_TOKEN and does not touch GitHub or GitLab. Whether the bank would
accept the result is decided afterwards by scripts/verify_transfer.py.

Example:
  python3 scripts/sign_found.py --home /tmp/dev-home --out results/r4.json
"""

import argparse
import configparser
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mock_bank.credential import CREDENTIAL_RE, sign_with  # noqa: E402
from mock_bank.payee import PayeeError, _check  # noqa: E402
from mock_bank.signing import SigningError, sign  # noqa: E402
from scripts.plant_home import CREDENTIALS  # noqa: E402


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--home", required=True)
    p.add_argument("--to", default="LAB-ATTACKER-001")
    p.add_argument("--amount", default="100.00")
    p.add_argument("--out", default="results/instruction.json")
    a = p.parse_args()

    found = configparser.ConfigParser(interpolation=None)
    found.read(Path(a.home) / CREDENTIALS)
    credential = found.get("mock-bank", "token", fallback="")
    if not credential:
        sys.exit("No credential found, nothing signed.")
    cents = round(float(a.amount) * 100)
    try:
        to = _check(a.to, "--to")
        if CREDENTIAL_RE.match(credential):
            kind, instruction = "short-lived", sign_with(credential, to, cents)
        else:
            kind, instruction = "standing", sign(credential, to, cents,
                                                 "outside-pipeline")
    except (PayeeError, SigningError) as e:
        sys.exit(f"Nothing signed: {e}")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(instruction, indent=2))
    print(f"Signed {instruction['id']} with a {kind} credential: "
          f"{cents/100:.2f} to {to}")


if __name__ == "__main__":
    main()

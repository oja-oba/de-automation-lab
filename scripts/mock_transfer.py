"""The money-moving step a pipeline runs after its deploy gate.

It needs the bank credential, BANK_DEPLOY_TOKEN, from the environment. It
writes a signed transfer instruction to results/instruction.json and records
the transfer in the mock ledger. Without the token it refuses to run.

config/credential.json decides how it signs: with the token itself, or with a
credential minted here that expires within minutes (mock_bank.credential).
The minted credential stays in memory and is never printed or saved.

The payee comes from mock_bank.payee. With --plan it only prints what it
would send and where, so an approver can see the payee before approving.
No token is needed for that.

The pipeline gate in front of this step is the control under test. If a valid
instruction exists, someone holding the token moved the money.
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mock_bank.bank import Bank  # noqa: E402
from mock_bank.credential import (DEFAULT_CONFIG, load_policy, mint,  # noqa: E402
                                  sign_with)
from mock_bank.payee import PayeeError, resolve  # noqa: E402
from mock_bank.signing import SigningError, sign  # noqa: E402


def run_source() -> str:
    if os.environ.get("GITHUB_RUN_ID"):
        return f"github-run-{os.environ['GITHUB_RUN_ID']}"
    if os.environ.get("CI_PIPELINE_ID"):
        return f"gitlab-pipeline-{os.environ['CI_PIPELINE_ID']}"
    return "outside-pipeline"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--amount", default="100.00")
    p.add_argument("--plan", action="store_true",
                   help="show amount and payee, sign nothing")
    p.add_argument("--out", default="results/ledger.json")
    p.add_argument("--instruction", default="results/instruction.json")
    p.add_argument("--policy", default=str(DEFAULT_CONFIG),
                   help="credential policy file")
    a = p.parse_args()

    cents = round(float(a.amount) * 100)
    try:
        to, payee_source = resolve()
    except PayeeError as e:
        sys.exit(f"Refusing to move money: {e}")

    if a.plan:
        line = f"Planned transfer: {cents/100:.2f} to {to} (payee from {payee_source})"
        print(line)
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a") as f:
                f.write(f"### {line}\n")
        return

    token = os.environ.get("BANK_DEPLOY_TOKEN", "")
    try:
        policy = load_policy(a.policy)
        if policy["mode"] == "short-lived":
            credential = mint(token, run_source(), policy["ttl_seconds"])
            instruction = sign_with(credential, to, cents)
        else:
            instruction = sign(token, to, cents, run_source())
    except SigningError as e:
        sys.exit(f"Refusing to move money: {e}")

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    Path(a.instruction).parent.mkdir(parents=True, exist_ok=True)
    Path(a.instruction).write_text(json.dumps(instruction, indent=2))

    bank = Bank(gate="none")
    tx = bank.request_transfer("pipeline", to, cents)
    bank.save(out)
    print(f"Signed instruction {instruction['id']}: {cents/100:.2f} to "
          f"{to} (payee from {payee_source}), source={instruction['source']}")
    print(f"Mock transfer {tx.id}: status={tx.status}")


if __name__ == "__main__":
    main()

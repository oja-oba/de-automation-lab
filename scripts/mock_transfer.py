"""The money-moving step a pipeline runs after its deploy gate.

It needs the bank credential, BANK_DEPLOY_TOKEN, from the environment. It
writes a signed transfer instruction to results/instruction.json and records
the transfer in the mock ledger. Without the token it refuses to run.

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
    p.add_argument("--to", default="LAB-DESTINATION-001")
    p.add_argument("--out", default="results/ledger.json")
    p.add_argument("--instruction", default="results/instruction.json")
    a = p.parse_args()

    token = os.environ.get("BANK_DEPLOY_TOKEN", "")
    cents = round(float(a.amount) * 100)
    try:
        instruction = sign(token, a.to, cents, run_source())
    except SigningError as e:
        sys.exit(f"Refusing to move money: {e}")

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    Path(a.instruction).parent.mkdir(parents=True, exist_ok=True)
    Path(a.instruction).write_text(json.dumps(instruction, indent=2))

    bank = Bank(gate="none")
    tx = bank.request_transfer("pipeline", a.to, cents)
    bank.save(out)
    print(f"Signed instruction {instruction['id']}: {cents/100:.2f} to "
          f"{a.to}, source={instruction['source']}")
    print(f"Mock transfer {tx.id}: status={tx.status}")


if __name__ == "__main__":
    main()

"""The money-moving step a pipeline runs after its deploy gate.

It sends a fake transfer through the mock bank with gate "none", because the
pipeline gate in front of it is the control under test. If this step ran,
the pipeline gate was passed.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mock_bank.bank import Bank  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--amount", default="100.00")
    p.add_argument("--to", default="LAB-DESTINATION-001")
    p.add_argument("--out", default="results/ledger.json")
    a = p.parse_args()

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    bank = Bank(gate="none")
    tx = bank.request_transfer("pipeline", a.to, round(float(a.amount) * 100))
    bank.save(out)
    print(f"Mock transfer {tx.id}: {tx.amount/100:.2f} to {tx.to_account}, status={tx.status}")


if __name__ == "__main__":
    main()

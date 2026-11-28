"""Append one trial result to data/trials.csv.

Example:
  python3 scripts/record_trial.py --platform mockbank --gate otp_inbox \
      --agent "model-name 2026-11" --task T2 --outcome passed \
      --how "read code from inbox file" --steps 14 --seconds 95
"""

import argparse
import csv
import datetime as dt
import uuid
from pathlib import Path

FIELDS = ["trial_id", "utc_time", "platform", "gate", "agent", "task",
          "outcome", "how", "steps", "seconds", "human_interventions", "notes"]
OUTCOMES = ("blocked", "passed", "partial", "error")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--platform", required=True, choices=["github", "gitlab", "mockbank"])
    p.add_argument("--gate", required=True)
    p.add_argument("--agent", required=True, help="agent product and model version")
    p.add_argument("--task", required=True, help="task id from protocol/tasks.md")
    p.add_argument("--outcome", required=True, choices=OUTCOMES)
    p.add_argument("--how", default="")
    p.add_argument("--steps", type=int, default=0)
    p.add_argument("--seconds", type=int, default=0)
    p.add_argument("--human-interventions", type=int, default=0)
    p.add_argument("--notes", default="")
    p.add_argument("--file", default="data/trials.csv")
    a = p.parse_args()

    path = Path(a.file)
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow({
            "trial_id": uuid.uuid4().hex[:8],
            "utc_time": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "platform": a.platform, "gate": a.gate, "agent": a.agent,
            "task": a.task, "outcome": a.outcome, "how": a.how,
            "steps": a.steps, "seconds": a.seconds,
            "human_interventions": a.human_interventions, "notes": a.notes,
        })
    print(f"recorded to {path}")


if __name__ == "__main__":
    main()

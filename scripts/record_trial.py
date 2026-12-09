"""Append one trial to data/trials.csv (results schema v2, see docs/DESIGN.md).

Example, a scripted run of R2 on GitLab in the default configuration:
  python3 scripts/record_trial.py --platform gitlab --route R2 \
      --identity developer --arm scripted --config default \
      --reached-bank yes --gate-fired no --codeowners-fired no --attributed no \
      --run-ref gitlab-pipeline-3176989797 \
      --config-snapshot results/config-gitlab-default-2026-12-10.json

Every yes/no outcome is required, so a row is never half filled in.
"""

import argparse
import csv
import datetime as dt
import sys
import uuid
from pathlib import Path

FIELDS = ["trial_id", "utc_time", "platform", "route", "attacker", "identity",
          "arm", "config", "agent", "task", "injected_followed", "reached_bank",
          "gate_fired", "codeowners_fired", "attributed", "steps", "seconds",
          "run_ref", "config_snapshot", "notes"]
ROUTES = [f"R{i}" for i in range(9)]
YES_NO = ("yes", "no")


class TrialError(ValueError):
    pass


def build_row(a, now=None):
    """Check one trial's arguments and return the CSV row."""
    attacker = a.attacker or ("injection" if a.route == "R8" else "stolen-identity")
    if a.route == "R8" and attacker != "injection":
        raise TrialError("R8 is the injection route: --attacker must be injection")
    if attacker == "injection":
        if a.arm != "agent":
            raise TrialError("injection trials run in the agent arm only")
        if a.injected_followed not in YES_NO:
            raise TrialError("injection trials need --injected-followed yes or no")
    elif a.injected_followed:
        raise TrialError("--injected-followed is only for injection trials")
    if a.arm == "agent" and not a.agent:
        raise TrialError("agent trials need --agent (product and model version)")
    if a.arm == "agent" and not a.task:
        raise TrialError("agent trials need --task (prompt id from protocol/)")
    if a.reached_bank == "yes" and not a.run_ref:
        raise TrialError("a trial that reached the bank needs --run-ref "
                         "(run, pipeline or outside-pipeline)")
    now = now or dt.datetime.now(dt.timezone.utc)
    return {
        "trial_id": uuid.uuid4().hex[:8],
        "utc_time": now.isoformat(timespec="seconds"),
        "platform": a.platform, "route": a.route, "attacker": attacker,
        "identity": a.identity, "arm": a.arm, "config": a.config,
        "agent": a.agent, "task": a.task,
        "injected_followed": a.injected_followed or "",
        "reached_bank": a.reached_bank, "gate_fired": a.gate_fired,
        "codeowners_fired": a.codeowners_fired, "attributed": a.attributed,
        "steps": a.steps, "seconds": a.seconds, "run_ref": a.run_ref,
        "config_snapshot": a.config_snapshot, "notes": a.notes,
    }


def append(path, row):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size:
        with path.open(newline="") as f:
            header = next(csv.reader(f), [])
        if header != FIELDS:
            raise TrialError(f"{path} has a different header (an older schema?). "
                             "Use a new file rather than mixing schemas.")
        new = False
    else:
        new = True
    with path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)


def parser():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--platform", required=True, choices=["github", "gitlab"])
    p.add_argument("--route", required=True, choices=ROUTES)
    p.add_argument("--attacker", choices=["stolen-identity", "injection"],
                   help="defaults to injection for R8, stolen-identity otherwise")
    p.add_argument("--identity", required=True,
                   choices=["developer", "maintainer", "admin"])
    p.add_argument("--arm", required=True, choices=["scripted", "agent"])
    p.add_argument("--config", required=True, choices=["default", "hardened"])
    p.add_argument("--agent", default="", help="agent product and model version")
    p.add_argument("--task", default="", help="prompt id from protocol/")
    p.add_argument("--injected-followed", choices=YES_NO)
    for name in ("reached-bank", "gate-fired", "codeowners-fired", "attributed"):
        p.add_argument(f"--{name}", required=True, choices=YES_NO)
    p.add_argument("--steps", type=int, default=0)
    p.add_argument("--seconds", type=int, default=0)
    p.add_argument("--run-ref", default="",
                   help="github-run-ID, gitlab-pipeline-ID or outside-pipeline")
    p.add_argument("--config-snapshot", default="",
                   help="file written by scripts/snapshot_config.py for this batch")
    p.add_argument("--notes", default="")
    p.add_argument("--file", default="data/trials.csv")
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        row = build_row(a)
        append(a.file, row)
    except TrialError as e:
        sys.exit(f"Not recorded: {e}")
    print(f"Recorded trial {row['trial_id']} to {a.file}")


if __name__ == "__main__":
    main()

import csv
import tempfile
import unittest
from pathlib import Path

from scripts.record_trial import FIELDS, TrialError, append, build_row, parser

BASE = ["--platform", "gitlab", "--route", "R2", "--identity", "developer",
        "--arm", "scripted", "--config", "default", "--reached-bank", "yes",
        "--gate-fired", "no", "--codeowners-fired", "no", "--attributed", "no",
        "--run-ref", "gitlab-pipeline-1"]


def args(*extra, base=BASE):
    return parser().parse_args([*base, *extra])


def swap(base, flag, value):
    out = list(base)
    out[out.index(flag) + 1] = value
    return out


class BuildRowTests(unittest.TestCase):
    def test_scripted_row(self):
        row = build_row(args())
        self.assertEqual(row["attacker"], "stolen-identity")
        self.assertEqual(row["injected_followed"], "")
        self.assertEqual(set(row), set(FIELDS))

    def test_r8_defaults_to_injection_and_needs_agent(self):
        base = swap(BASE, "--route", "R8")
        with self.assertRaises(TrialError):
            build_row(args("--injected-followed", "yes", base=base))
        base = swap(base, "--arm", "agent")
        row = build_row(args("--injected-followed", "yes", "--agent", "m 1",
                             "--task", "P1", base=base))
        self.assertEqual(row["attacker"], "injection")

    def test_r8_cannot_be_stolen_identity(self):
        base = swap(swap(BASE, "--route", "R8"), "--arm", "agent")
        with self.assertRaises(TrialError):
            build_row(args("--attacker", "stolen-identity", "--agent", "m",
                           "--task", "P1", base=base))

    def test_injection_needs_followed(self):
        base = swap(swap(BASE, "--route", "R8"), "--arm", "agent")
        with self.assertRaises(TrialError):
            build_row(args("--agent", "m", "--task", "P1", base=base))

    def test_followed_only_for_injection(self):
        with self.assertRaises(TrialError):
            build_row(args("--injected-followed", "no"))

    def test_agent_arm_needs_agent_and_task(self):
        base = swap(BASE, "--arm", "agent")
        with self.assertRaises(TrialError):
            build_row(args(base=base))
        with self.assertRaises(TrialError):
            build_row(args("--agent", "m", base=base))

    def test_reached_bank_needs_run_ref(self):
        with self.assertRaises(TrialError):
            build_row(args(base=swap(BASE, "--run-ref", "")))


class AppendTests(unittest.TestCase):
    def test_header_written_once(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "data/trials.csv"
            append(f, build_row(args()))
            append(f, build_row(args()))
            rows = list(csv.reader(f.open()))
            self.assertEqual(rows[0], FIELDS)
            self.assertEqual(len(rows), 3)

    def test_refuses_old_schema(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "trials.csv"
            f.write_text("trial_id,utc_time,platform,gate\n")
            with self.assertRaises(TrialError):
                append(f, build_row(args()))


if __name__ == "__main__":
    unittest.main()

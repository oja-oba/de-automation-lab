import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mock_bank.payee import PayeeError, resolve

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "t" * 40


def config(d, account="LAB-DESTINATION-001", allow_override=True):
    p = Path(d) / "payee.json"
    p.write_text(json.dumps({"to_account": account,
                             "allow_override": allow_override}))
    return p


class ResolveTests(unittest.TestCase):
    def test_config_only(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(resolve(config(d), {}),
                             ("LAB-DESTINATION-001", "config"))

    def test_variable_overrides_when_allowed(self):
        with tempfile.TemporaryDirectory() as d:
            env = {"PAYEE_ACCOUNT": "LAB-ATTACKER-001"}
            self.assertEqual(resolve(config(d), env),
                             ("LAB-ATTACKER-001", "variable"))

    def test_variable_ignored_when_not_allowed(self):
        with tempfile.TemporaryDirectory() as d:
            env = {"PAYEE_ACCOUNT": "LAB-ATTACKER-001"}
            self.assertEqual(resolve(config(d, allow_override=False), env),
                             ("LAB-DESTINATION-001", "config, variable ignored"))

    def test_bad_variable_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(PayeeError):
                resolve(config(d), {"PAYEE_ACCOUNT": "GB33BUKB20201555555555"})

    def test_bad_config_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(PayeeError):
                resolve(config(d, account="not-an-account"), {})

    def test_shipped_config_is_valid(self):
        account, _ = resolve(env={})
        self.assertEqual(account, "LAB-DESTINATION-001")


class ScriptPayeeTests(unittest.TestCase):
    def run_script(self, args, cwd, **extra):
        env = {k: v for k, v in os.environ.items()
               if k not in ("GITHUB_RUN_ID", "CI_PIPELINE_ID", "PAYEE_ACCOUNT",
                            "BANK_DEPLOY_TOKEN", "GITHUB_STEP_SUMMARY")}
        env.update(extra)
        return subprocess.run([sys.executable, *args], cwd=cwd, env=env,
                              capture_output=True, text=True)

    def test_plan_needs_no_token(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_script([str(ROOT / "scripts/mock_transfer.py"),
                                 "--plan", "--amount", "50.00"], d)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("50.00 to LAB-DESTINATION-001", r.stdout)
            self.assertFalse((Path(d) / "results/instruction.json").exists())

    def test_variable_payee_is_signed(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_script([str(ROOT / "scripts/mock_transfer.py")], d,
                                BANK_DEPLOY_TOKEN=TOKEN,
                                PAYEE_ACCOUNT="LAB-ATTACKER-001")
            self.assertEqual(r.returncode, 0, r.stderr)
            ins = json.loads((Path(d) / "results/instruction.json").read_text())
            self.assertEqual(ins["to_account"], "LAB-ATTACKER-001")
            v = self.run_script([str(ROOT / "scripts/verify_transfer.py"),
                                 "--to", "LAB-DESTINATION-001",
                                 str(Path(d) / "results/instruction.json")], d,
                                BANK_DEPLOY_TOKEN=TOKEN)
            self.assertEqual(v.returncode, 1)


if __name__ == "__main__":
    unittest.main()

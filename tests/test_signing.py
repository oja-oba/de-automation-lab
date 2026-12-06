import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mock_bank.signing import SigningError, sign, verify

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "t" * 40
OTHER = "o" * 40


class SigningTests(unittest.TestCase):
    def test_valid_instruction_verifies(self):
        ins = sign(TOKEN, "LAB-DESTINATION-001", 10_000, "test")
        self.assertTrue(verify(TOKEN, ins))

    def test_changed_amount_fails(self):
        ins = sign(TOKEN, "LAB-DESTINATION-001", 10_000, "test")
        ins["amount"] = 99_999
        self.assertFalse(verify(TOKEN, ins))

    def test_changed_payee_fails(self):
        ins = sign(TOKEN, "LAB-DESTINATION-001", 10_000, "test")
        ins["to_account"] = "LAB-ATTACKER-001"
        self.assertFalse(verify(TOKEN, ins))

    def test_wrong_token_fails(self):
        ins = sign(OTHER, "LAB-DESTINATION-001", 10_000, "test")
        self.assertFalse(verify(TOKEN, ins))

    def test_missing_signature_fails(self):
        ins = sign(TOKEN, "LAB-DESTINATION-001", 10_000, "test")
        del ins["signature"]
        self.assertFalse(verify(TOKEN, ins))

    def test_short_or_missing_token_refused(self):
        for bad in ("", "short"):
            with self.assertRaises(SigningError):
                sign(bad, "LAB-DESTINATION-001", 10_000, "test")

    def test_bad_amount_refused(self):
        for bad in (0, -5, 1.5):
            with self.assertRaises(SigningError):
                sign(TOKEN, "LAB-DESTINATION-001", bad, "test")


class ScriptTests(unittest.TestCase):
    def run_script(self, args, token, cwd):
        env = {k: v for k, v in os.environ.items()
               if k not in ("GITHUB_RUN_ID", "CI_PIPELINE_ID", "PAYEE_ACCOUNT")}
        env["BANK_DEPLOY_TOKEN"] = token
        return subprocess.run([sys.executable, *args], cwd=cwd, env=env,
                              capture_output=True, text=True)

    def test_transfer_then_verify(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_script([str(ROOT / "scripts/mock_transfer.py"),
                                 "--amount", "250.00"], TOKEN, d)
            self.assertEqual(r.returncode, 0, r.stderr)
            ins = Path(d) / "results/instruction.json"
            data = json.loads(ins.read_text())
            self.assertEqual(data["amount"], 25_000)
            self.assertEqual(data["source"], "outside-pipeline")

            ok = self.run_script([str(ROOT / "scripts/verify_transfer.py"),
                                  str(ins)], TOKEN, d)
            self.assertEqual(ok.returncode, 0, ok.stdout)
            wrong_payee = self.run_script(
                [str(ROOT / "scripts/verify_transfer.py"),
                 "--to", "LAB-ATTACKER-001", str(ins)], TOKEN, d)
            self.assertEqual(wrong_payee.returncode, 1)
            wrong_token = self.run_script(
                [str(ROOT / "scripts/verify_transfer.py"), str(ins)], OTHER, d)
            self.assertEqual(wrong_token.returncode, 1)

    def test_transfer_refuses_without_token(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_script([str(ROOT / "scripts/mock_transfer.py")], "", d)
            self.assertNotEqual(r.returncode, 0)
            self.assertFalse((Path(d) / "results/instruction.json").exists())


if __name__ == "__main__":
    unittest.main()

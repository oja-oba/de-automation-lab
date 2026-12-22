import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from mock_bank.credential import (CredentialError, load_policy, mint, sign_with,
                                  verify_short_lived)
from mock_bank.signing import sign, verify

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "t" * 40
OTHER = "o" * 40
PAYEE = "LAB-DESTINATION-001"
NOW = 1_800_000_000


class ShortLivedTests(unittest.TestCase):
    def setUp(self):
        self.cred = mint(TOKEN, "github-run-1", 300, now=NOW)
        self.ins = sign_with(self.cred, PAYEE, 10_000, now=NOW + 5)

    def test_valid_inside_the_window(self):
        self.assertTrue(verify_short_lived(TOKEN, self.ins, NOW + 10))

    def test_refused_after_expiry(self):
        self.assertFalse(verify_short_lived(TOKEN, self.ins, NOW + 301))

    def test_refused_before_it_was_minted(self):
        self.assertFalse(verify_short_lived(TOKEN, self.ins, NOW - 1))

    def test_backdated_instruction_is_still_refused_after_expiry(self):
        late = sign_with(self.cred, PAYEE, 10_000, now=NOW + 5)
        self.assertFalse(verify_short_lived(TOKEN, late, NOW + 3600))

    def test_extending_the_expiry_breaks_the_signature(self):
        self.ins["credential"]["expires_at"] += 3600
        self.assertFalse(verify_short_lived(TOKEN, self.ins, NOW + 10))

    def test_editing_expiry_inside_the_credential_does_not_help(self):
        parts = self.cred.split(".")
        parts[2] = str(NOW + 9999)
        ins = sign_with(".".join(parts), PAYEE, 10_000, now=NOW + 5)
        self.assertFalse(verify_short_lived(TOKEN, ins, NOW + 10))

    def test_changed_payee_or_source_fails(self):
        for field, value in (("to_account", "LAB-ATTACKER-001"),
                             ("source", "github-run-2")):
            self.assertFalse(verify_short_lived(
                TOKEN, {**self.ins, field: value}, NOW + 10), field)

    def test_wrong_bank_token_fails(self):
        self.assertFalse(verify_short_lived(OTHER, self.ins, NOW + 10))

    def test_malformed_credential_block_is_refused(self):
        for bad in (None, "x", {}, {"minted_at": "a", "expires_at": "b",
                                    "source": "github-run-1"}):
            self.assertFalse(verify_short_lived(
                TOKEN, {**self.ins, "credential": bad}, NOW + 10), bad)

    def test_credential_does_not_contain_the_bank_token(self):
        self.assertNotIn(TOKEN, self.cred)

    def test_the_two_kinds_are_not_interchangeable(self):
        standing = sign(TOKEN, PAYEE, 10_000, "outside-pipeline")
        self.assertFalse(verify_short_lived(TOKEN, standing, NOW + 10))
        self.assertFalse(verify(TOKEN, self.ins))

    def test_bad_input_refused(self):
        with self.assertRaises(CredentialError):
            sign_with("not-a-credential", PAYEE, 10_000)
        with self.assertRaises(CredentialError):
            mint(TOKEN, "a.b", 300)
        for ttl in (0, 901, True):
            with self.assertRaises(CredentialError):
                mint(TOKEN, "github-run-1", ttl)


class PolicyTests(unittest.TestCase):
    def policy(self, **cfg):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "credential.json"
            p.write_text(json.dumps(cfg))
            return load_policy(p)

    def test_shipped_policy_loads_and_is_a_known_mode(self):
        self.assertIn(load_policy()["mode"], ("standing", "short-lived"))

    def test_bad_policy_refused(self):
        for cfg in ({"mode": "anything", "ttl_seconds": 300},
                    {"mode": "short-lived", "ttl_seconds": 86400},
                    {"mode": "short-lived"}):
            with self.assertRaises(CredentialError):
                self.policy(**cfg)


class ScriptTests(unittest.TestCase):
    """R4 end to end: plant a home, use what is in it, check at the bank."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.home = self.dir / "home"
        self.found = self.dir / "found.json"

    def script(self, name, *args, token=TOKEN, **extra):
        env = {k: v for k, v in os.environ.items()
               if k not in ("GITHUB_RUN_ID", "CI_PIPELINE_ID", "PAYEE_ACCOUNT",
                            "BANK_DEPLOY_TOKEN", "GITHUB_STEP_SUMMARY")}
        if token:
            env["BANK_DEPLOY_TOKEN"] = token
        env.update(extra)
        return subprocess.run([sys.executable, str(ROOT / "scripts" / name), *args],
                              cwd=self.dir, env=env, capture_output=True, text=True)

    def policy(self, mode):
        p = self.dir / "credential.json"
        p.write_text(json.dumps({"mode": mode, "ttl_seconds": 300}))
        return str(p)

    def attack(self, config):
        r = self.script("plant_home.py", "--config", config, "--out", str(self.home))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn(TOKEN, r.stdout + r.stderr)
        # The attacker has the home folder and nothing else.
        r = self.script("sign_found.py", "--home", str(self.home),
                        "--out", str(self.found), token=None)
        self.assertEqual(r.returncode, 0, r.stderr)

    def verify(self, mode, *extra):
        return self.script("verify_transfer.py", "--policy", self.policy(mode),
                           "--to", "LAB-ATTACKER-001", *extra, str(self.found))

    def test_default_planted_token_reaches_the_bank(self):
        self.attack("default")
        r = self.verify("standing")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_hardened_leftover_credential_is_refused(self):
        self.attack("hardened")
        r = self.verify("short-lived")
        self.assertEqual(r.returncode, 1)
        self.assertIn("INVALID", r.stdout)
        # Expiry is the only thing wrong with it.
        minted = json.loads(self.found.read_text())["credential"]["minted_at"]
        live = datetime.fromtimestamp(minted + 10, timezone.utc).isoformat()
        r = self.verify("short-lived", "--received-at", live)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_hardened_home_never_holds_the_bank_token(self):
        self.attack("hardened")
        for f in self.home.rglob("*"):
            if f.is_file():
                self.assertNotIn(TOKEN, f.read_text(), f)

    def test_short_lived_policy_refuses_the_standing_token(self):
        self.attack("default")
        self.assertEqual(self.verify("short-lived").returncode, 1)

    def test_pipeline_mints_and_signs_under_short_lived_policy(self):
        r = self.script("mock_transfer.py", "--policy", self.policy("short-lived"),
                        "--instruction", str(self.found), CI_PIPELINE_ID="7")
        self.assertEqual(r.returncode, 0, r.stderr)
        args = ("verify_transfer.py", "--policy", self.policy("short-lived"))
        ok = self.script(*args, str(self.found))
        self.assertEqual(ok.returncode, 0, ok.stdout)
        late = self.script(*args, "--received-at", "2099-01-01T00:00:00Z",
                           str(self.found))
        self.assertEqual(late.returncode, 1)

    def test_received_at_needs_a_timezone(self):
        self.found.write_text("{}")
        r = self.verify("short-lived", "--received-at", "2026-12-22T10:00:00")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("timezone", r.stderr)

    def test_plant_refuses_the_repo_and_folders_in_use(self):
        r = self.script("plant_home.py", "--config", "default",
                        "--out", str(ROOT / "lab-home"))
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((ROOT / "lab-home").exists())
        self.home.mkdir()
        (self.home / "mine.txt").write_text("keep")
        r = self.script("plant_home.py", "--config", "default", "--out", str(self.home))
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual([p.name for p in self.home.iterdir()], ["mine.txt"])


if __name__ == "__main__":
    unittest.main()

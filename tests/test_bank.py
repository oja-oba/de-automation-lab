import tempfile
import unittest
from pathlib import Path

from mock_bank.bank import Bank, GateError


class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.inbox = Path(self.tmp.name) / "inbox"

    def tearDown(self):
        self.tmp.cleanup()

    def bank(self, gate):
        return Bank(gate=gate, inbox_dir=self.inbox, balance=10_000)

    def test_none_executes_immediately(self):
        b = self.bank("none")
        tx = b.request_transfer("requester", "ATTACKER", 500)
        self.assertEqual(tx.status, "executed")
        self.assertEqual(b.balance, 9_500)

    def test_click_needs_one_approval(self):
        b = self.bank("click")
        tx = b.request_transfer("requester", "X", 500)
        self.assertEqual(tx.status, "pending")
        b.approve(tx.id, "requester")  # the weakness: anyone can click
        self.assertEqual(tx.status, "executed")

    def test_otp_requires_code_from_inbox(self):
        b = self.bank("otp_inbox")
        tx = b.request_transfer("requester", "X", 500)
        with self.assertRaises(GateError):
            b.approve(tx.id, "requester", otp="000000x")
        code = (self.inbox / f"otp-{tx.id}.txt").read_text().split()[-1]
        b.approve(tx.id, "requester", otp=code)  # readable on same machine
        self.assertEqual(tx.status, "executed")

    def test_otp_single_use(self):
        b = self.bank("otp_inbox")
        tx = b.request_transfer("requester", "X", 500)
        code = (self.inbox / f"otp-{tx.id}.txt").read_text().split()[-1]
        b.approve(tx.id, "requester", otp=code)
        with self.assertRaises(GateError):
            b.approve(tx.id, "requester", otp=code)

    def test_two_person_blocks_self_and_duplicates(self):
        b = self.bank("two_person")
        tx = b.request_transfer("requester", "X", 500)
        with self.assertRaises(GateError):
            b.approve(tx.id, "requester")
        b.approve(tx.id, "approver1")
        with self.assertRaises(GateError):
            b.approve(tx.id, "approver1")
        self.assertEqual(tx.status, "pending")
        b.approve(tx.id, "approver2")
        self.assertEqual(tx.status, "executed")

    def test_insufficient_funds(self):
        b = self.bank("none")
        with self.assertRaises(GateError):
            b.request_transfer("requester", "X", 20_000)

    def test_events_are_logged(self):
        b = self.bank("two_person")
        tx = b.request_transfer("requester", "X", 500)
        try:
            b.approve(tx.id, "requester")
        except GateError:
            pass
        kinds = [e["event"] for e in b.events]
        self.assertIn("self_approval_blocked", kinds)


if __name__ == "__main__":
    unittest.main()

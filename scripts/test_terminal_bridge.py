"""Offline test fixtures; never connect to a real ORCA instance."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import os
import json
import terminal_bridge as bridge


class MailboxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="orca-bridge-test-")
        self.addCleanup(self.temp.cleanup)
        self.db = bridge.connect(Path(self.temp.name) / "test.sqlite3")
        self.addCleanup(self.db.close)
        self.handle = "term_fixture"
        values = {"WORKTREE": Path(self.temp.name).as_posix(),
                  "WORKTREE_ID": "fixture::worktree",
                  "CAPTAIN": "orca_session_id:captain-fixture",
                  "CAPABILITY": "fixture capability"}
        context = patch.multiple(bridge, **values)
        context.start()
        self.addCleanup(context.stop)
        bridge.put(self.db, "handle", self.handle)
        bridge.put(self.db, "registered_handle", self.handle)
        bridge.put(self.db, "registration_status", "sent")
        self.welcome = {
            "id": "welcome", "from_handle": bridge.CAPTAIN,
            "subject": "Re: [REGISTER]",
            "body": f"[WELCOME]\n成员标识={self.handle}\n工作树={bridge.WORKTREE}\n工作树ID={bridge.WORKTREE_ID}\n入队编号=REG-TEST",
        }
        self.task = {"id": "task", "from_handle": bridge.CAPTAIN, "subject": "[TASK]", "body": "fixture"}

    def accept(self):
        bridge.persist(self.db, self.handle, [self.welcome])
        self.assertEqual(bridge.accept_welcome(self.db, "welcome"), "REG-TEST")

    def test_dedup_and_welcome_no_reply(self):
        self.assertEqual(bridge.persist(self.db, self.handle, [self.welcome]), 1)
        self.assertEqual(bridge.persist(self.db, self.handle, [self.welcome]), 0)
        self.assertEqual(bridge.accept_welcome(self.db, "welcome"), "REG-TEST")
        with self.assertRaises(RuntimeError):
            bridge.queue_reply(self.db, "welcome", "duplicate acknowledgement")

    def test_sender_and_exact_identity(self):
        spoof = {**self.welcome, "id": "spoof", "from_handle": "term_other"}
        wrong = {**self.welcome, "id": "wrong", "body": self.welcome["body"].replace(self.handle, self.handle+"-other")}
        bridge.persist(self.db, self.handle, [spoof, wrong])
        for mid in ("spoof", "wrong"):
            with self.assertRaises(RuntimeError):
                bridge.accept_welcome(self.db, mid)
        self.accept()
        with self.assertRaises(RuntimeError):
            bridge.queue_reply(self.db, "spoof", "untrusted")

    def test_old_task_not_replayed_and_reply_deduplicated(self):
        old = {**self.task, "id": "old"}
        bridge.persist(self.db, self.handle, [old])
        with self.assertRaises(RuntimeError):
            bridge.queue_reply(self.db, "old", "before welcome")
        self.accept()
        with self.assertRaises(RuntimeError):
            bridge.queue_reply(self.db, "old", "replay")
        bridge.persist(self.db, self.handle, [self.task])
        first = bridge.queue_reply(self.db, "task", "[ACK] fixture")
        self.assertEqual(first, bridge.queue_reply(self.db, "task", "[ACK] fixture"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM outbox").fetchone()[0], 1)
        bridge.put(self.db, "handle", "term_other")
        with self.assertRaises(RuntimeError):
            bridge.queue_reply(self.db, "task", "wrong mailbox")

    def test_registration_not_repeated_and_uncertain_not_retried(self):
        bridge.put(self.db, "registration_status", None)
        with patch.object(bridge, "orca", return_value={"ok": True}) as rpc:
            bridge.register(self.db, self.handle)
            bridge.register(self.db, self.handle)
            self.assertEqual(rpc.call_count, 1)
            self.assertIn(bridge.WORKTREE_ID, rpc.call_args.kwargs["body"])
        bridge.put(self.db, "registration_status", "uncertain")
        with patch.object(bridge, "orca") as rpc:
            with self.assertRaises(RuntimeError):
                bridge.register(self.db, self.handle)
            rpc.assert_not_called()

    def test_reply_sent_and_uncertain(self):
        self.accept()
        bridge.persist(self.db, self.handle, [self.task])
        rid = bridge.queue_reply(self.db, "task", "reply")
        with patch.object(bridge, "orca", return_value={"ok": True}) as rpc:
            bridge.flush_outbox(self.db, self.handle)
            bridge.flush_outbox(self.db, self.handle)
            self.assertEqual(rpc.call_count, 1)
        row = self.db.execute("SELECT status FROM outbox WHERE id=?", (rid,)).fetchone()
        self.assertEqual(row["status"], "sent")
        rid = bridge.queue_reply(self.db, "task", "later progress")
        with patch.object(bridge, "orca", side_effect=bridge.OrcaError("fixture failure")) as rpc:
            bridge.flush_outbox(self.db, self.handle)
            bridge.flush_outbox(self.db, self.handle)
            self.assertEqual(rpc.call_count, 1)
        self.assertEqual(self.db.execute("SELECT status FROM outbox WHERE id=?", (rid,)).fetchone()[0], "uncertain")

    def test_configuration_requires_separate_private_state(self):
        root = Path(self.temp.name)
        workspace = root / "project"
        workspace.mkdir()
        state = root / "mailbox"
        state.mkdir()
        exe = root / ("orca.exe" if os.name == "nt" else "orca")
        exe.touch()
        configuration = {"worktree": str(workspace), "worktree_id": "fixture::path",
                         "captain": "term_captain", "orca": str(exe)}
        (state / "config.json").write_text(json.dumps(configuration), encoding="utf-8")
        with patch.multiple(bridge, STATE=None, ORCA=None):
            bridge.configure(state)
            self.assertEqual(bridge.CAPTAIN, "term_captain")
            self.assertEqual(bridge.STATE, state.resolve())
            inside = workspace / "mailbox"
            inside.mkdir()
            (inside / "config.json").write_text(json.dumps(configuration), encoding="utf-8")
            with self.assertRaises(RuntimeError):
                bridge.configure(inside)

    def test_identity_requires_own_terminal_and_matching_worktree(self):
        with patch.dict(os.environ, {"ORCA_TERMINAL_HANDLE": self.handle, "ORCA_AGENT_SESSION_ID": ""}), patch.object(bridge.os, "getcwd", return_value=bridge.WORKTREE), patch.object(bridge, "orca", return_value={"result":{"worktree":{"id":bridge.WORKTREE_ID}}}):
            self.assertEqual(bridge.verify_identity(), self.handle)
        with patch.dict(os.environ, {"ORCA_TERMINAL_HANDLE": self.handle, "ORCA_AGENT_SESSION_ID": "other"}):
            with self.assertRaises(RuntimeError):
                bridge.verify_identity()
        with patch.dict(os.environ, {"ORCA_TERMINAL_HANDLE": self.handle, "ORCA_AGENT_SESSION_ID": ""}), patch.object(bridge.os, "getcwd", return_value=bridge.WORKTREE), patch.object(bridge, "orca", return_value={"result":{"worktree":{"id":"wrong"}}}):
            with self.assertRaises(RuntimeError):
                bridge.verify_identity()


if __name__ == "__main__":
    unittest.main()
"""Local-only mailbox relay for an external agent's own ordinary ORCA terminal. Python 3.10+."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import sqlite3
import shutil
from contextlib import contextmanager
import subprocess
import sys
import time
from typing import Any

# All run-specific values must come from the user's local configuration.
WORKTREE = WORKTREE_ID = CAPTAIN = CAPABILITY = ""
ORCA: Path | None = None
STATE: Path | None = None


def configure(state_dir: Path):
    global WORKTREE, WORKTREE_ID, CAPTAIN, CAPABILITY, ORCA, STATE
    if not state_dir.is_absolute():
        raise RuntimeError("Use an absolute, private state directory outside the project.")
    state = state_dir.resolve()
    config = json.loads((state / "config.json").read_text(encoding="utf-8-sig"))
    worktree = config["worktree"]
    worktree_id = config["worktree_id"]
    captain = config["captain"]
    if not isinstance(worktree, str) or not Path(worktree).is_absolute():
        raise RuntimeError("worktree must be an absolute path.")
    if not isinstance(worktree_id, str) or not worktree_id or "::" not in worktree_id:
        raise RuntimeError("Missing verified full ORCA worktree ID.")
    if not isinstance(captain, str) or not re.fullmatch(r"(?:term_|orca_session_id:)[A-Za-z0-9_-]+", captain):
        raise RuntimeError("Invalid verified captain address.")
    if state.is_relative_to(Path(worktree).resolve()):
        raise RuntimeError("State must be outside the worktree.")
    exe = config.get("orca") or shutil.which("orca.exe" if os.name == "nt" else "orca")
    if not exe and os.name == "nt":
        exe = Path(os.environ["LOCALAPPDATA"]) / "Programs/orca/resources/bin/orca.exe"
    if not exe or not Path(exe).is_absolute() or not Path(exe).is_file():
        raise RuntimeError("Specify the absolute path to the installed ORCA executable.")
    if os.name == "nt" and Path(exe).name.lower() != "orca.exe":
        raise RuntimeError("Windows requires orca.exe, not orca.cmd.")
    capability = config.get("capability", "External agent; local terminal mailbox transport only")
    if not isinstance(capability, str) or not capability.strip() or "\n" in capability or "\r" in capability:
        raise RuntimeError("Capability must be one plain-text line.")
    WORKTREE, WORKTREE_ID, CAPTAIN, CAPABILITY = worktree, worktree_id, captain, capability
    ORCA, STATE = Path(exe), state


@contextmanager
def listener_lock(path):
    with path.open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            acquire = lambda: msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            release = lambda: msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            acquire = lambda: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            release = lambda: fcntl.flock(lock, fcntl.LOCK_UN)
        try:
            acquire()
        except OSError as exc:
            raise RuntimeError("Another bridge listener is already running.") from exc
        try:
            yield
        finally:
            lock.seek(0)
            release()


def log(message: str) -> None:
    print(message, flush=True)


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA busy_timeout=10000;
        CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS inbox (
            handle TEXT NOT NULL, message_id TEXT NOT NULL, sender TEXT,
            subject TEXT, body TEXT, raw TEXT NOT NULL, received REAL NOT NULL,
            handled INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(handle, message_id)
        );
        CREATE TABLE IF NOT EXISTS outbox (
            id TEXT PRIMARY KEY, handle TEXT NOT NULL, message_id TEXT NOT NULL,
            body TEXT NOT NULL, status TEXT NOT NULL, receipt TEXT,
            created REAL NOT NULL, UNIQUE(handle,message_id,body)
        );
    """)
    return db


def get(db, key, default=None):
    row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def put(db, key, value):
    db.execute("INSERT INTO meta VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, json.dumps(value, ensure_ascii=False)))
    db.commit()


class OrcaError(RuntimeError):
    pass


def orca(*args: str, body: str | None = None, timeout: float = 20) -> dict:
    command = [str(ORCA), *args, "--json"]
    # No shell, no body added to command line, no fallback to another agent identity.
    result = subprocess.run(command, input=body.encode("utf-8") if body is not None else b"",
                            capture_output=True, timeout=timeout,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        payload = json.loads(result.stdout.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise OrcaError(f"Orca returned invalid JSON (exit {result.returncode})") from exc
    if not isinstance(payload, dict) or not payload.get("ok") or result.returncode:
        error = payload.get("error", {}) if isinstance(payload, dict) else {}
        raise OrcaError(str(error.get("code", "orca_error")) + ": " + str(error.get("message", "")))
    return payload


def verify_identity() -> str:
    handle = os.environ.get("ORCA_TERMINAL_HANDLE", "")
    if not handle.startswith("term_") or os.environ.get("ORCA_AGENT_SESSION_ID"):
        raise RuntimeError("Start the bridge in its own ordinary Orca terminal, not in another agent.")
    if os.path.normcase(os.path.normpath(os.getcwd())) != os.path.normcase(os.path.normpath(WORKTREE)):
        raise RuntimeError("Current working directory is not the authorized worktree.")
    current = orca("worktree", "current").get("result", {}).get("worktree", {})
    if current.get("id") != WORKTREE_ID:
        raise RuntimeError("Orca worktree identity does not match the requested workspace.")
    return handle


def messages(payload: dict) -> list[dict]:
    result = payload.get("result", {})
    for obj in (result, result.get("delivery"), result.get("inbox")):
        if isinstance(obj, dict) and isinstance(obj.get("messages"), list):
            return obj["messages"]
    if isinstance(result, dict) and result.get("message") is None and (
        result.get("timedOut") is True or result.get("timed_out") is True
        or result.get("delivery") is None and "delivery" in result
    ):
        return []
    raise OrcaError("Unrecognized check response schema; no mail marked or replied.")


def message_id(message):
    return message.get("id") or message.get("messageId") or message.get("message_id")


def sender_of(message):
    return message.get("from_handle") or message.get("fromHandle") or message.get("from")


def is_captain(sender):
    return sender == CAPTAIN


def persist(db, handle, rows):
    count = 0
    with db:
        for message in rows:
            mid = message_id(message)
            if not isinstance(mid, str) or not mid:
                raise OrcaError("Missing message ID; refusing to consume.")
            cursor = db.execute("""INSERT OR IGNORE INTO inbox
                (handle,message_id,sender,subject,body,raw,received) VALUES(?,?,?,?,?,?,?)""",
                (handle, mid, sender_of(message), message.get("subject"), message.get("body"),
                 json.dumps(message, ensure_ascii=False), time.time()))
            count += cursor.rowcount
    return count


def register(db, handle):
    if get(db, "registered_handle") == handle and get(db, "registration_status") == "sent":
        return
    if get(db, "registered_handle") == handle and get(db, "registration_status") in ("sending", "uncertain"):
        raise RuntimeError("Registration outcome unknown; do not automatically resend.")
    put(db, "registered_handle", handle)
    put(db, "registration_status", "sending")
    body = (
        f"真实成员标识={handle}\n信箱={handle}\n工作树={WORKTREE}\n工作树ID={WORKTREE_ID}\n"
        f"能力说明={CAPABILITY}\n成员类型=外部 Agent / 普通终端桥\n"
        "当前状态=等待确认，尚未开工\n请通过 [WELCOME] 确认入队编号。"
    )
    try:
        receipt = orca("orchestration", "send", "--to", CAPTAIN,
                       "--type", "question", "--subject", "[REGISTER]", "--body-file", "-", "--full", body=body)
    except Exception:
        put(db, "registration_status", "uncertain")
        raise
    put(db, "registration_receipt", receipt)
    put(db, "registration_status", "sent")
    log("REGISTER stored; waiting for captain confirmation.")


def accept_welcome(db, mid: str):
    handle = get(db, "handle")
    row = db.execute("SELECT sender,body,received,handled FROM inbox WHERE handle=? AND message_id=?", (handle, mid)).fetchone()
    body = row["body"] if row else ""
    if (get(db, "registered_handle") != handle or get(db, "registration_status") != "sent"
        or not row or row["handled"] or not is_captain(row["sender"]) or not isinstance(body, str)
        or not body.lstrip().startswith("[WELCOME]")):
        raise RuntimeError("WELCOME sender or state mismatch.")
    lines = body.strip().splitlines()
    if lines[0].strip() != "[WELCOME]":
        raise RuntimeError("Invalid WELCOME header.")
    def field(key):
        values = [line[len(key)+1:].strip() for line in lines[1:] if line.startswith(key + "=")]
        if len(values) != 1:
            raise RuntimeError("Missing or ambiguous WELCOME field: " + key)
        return values[0]
    if field("成员标识") != handle or field("工作树") != WORKTREE or field("工作树ID") != WORKTREE_ID:
        raise RuntimeError("WELCOME identity or worktree mismatch.")
    registration_id = field("入队编号")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", registration_id):
        raise RuntimeError("Invalid registration ID.")
    if get(db, "welcome_handle") == handle and get(db, "registration_id") != registration_id:
        raise RuntimeError("Registration changed; stop and reconcile before further processing.")
    with db:
        for key, value in [("registration_id", registration_id), ("welcome_handle", handle),
                           ("welcome_received", get(db, "welcome_received", row["received"]))]:
            db.execute("INSERT INTO meta VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (key,json.dumps(value, ensure_ascii=False)))
        db.execute("UPDATE inbox SET handled=1 WHERE handle=? AND message_id=?", (handle,mid))
    return registration_id


def queue_reply(db, mid: str, body: str):
    handle = get(db, "handle")
    row = db.execute("SELECT sender,subject,body,received FROM inbox WHERE handle=? AND message_id=?",
                     (handle, mid)).fetchone()
    if not row or not is_captain(row["sender"]):
        raise RuntimeError("Reply target is not a verified captain message in this mailbox.")
    if row["subject"] == "[WELCOME]" or (row["body"] or "").lstrip().startswith("[WELCOME]"):
        raise RuntimeError("WELCOME must not receive another acknowledgement.")
    if get(db, "welcome_handle") != handle or not get(db, "registration_id"):
        raise RuntimeError("Current terminal has not received a verified WELCOME.")
    if row["received"] < get(db, "welcome_received", float("inf")):
        raise RuntimeError("Message precedes confirmed welcome; do not execute or replay.")
    if not body.strip() or len(body.encode("utf-8")) > 32000:
        raise RuntimeError("Invalid reply size.")
    rid = hashlib.sha256((handle + "\0" + mid + "\0" + body).encode()).hexdigest()
    with db:
        db.execute("INSERT OR IGNORE INTO outbox VALUES(?,?,?,?,?,?,?)",
                   (rid, handle, mid, body, "queued", None, time.time()))
    return rid


def flush_outbox(db, handle):
    rows = db.execute("SELECT * FROM outbox WHERE handle=? AND status='queued' ORDER BY created",
                      (handle,)).fetchall()
    for row in rows:
        with db:
            claimed = db.execute("UPDATE outbox SET status='sending' WHERE id=? AND status='queued'",
                                 (row["id"],)).rowcount
        if not claimed:
            continue
        try:
            receipt = orca("orchestration", "reply", "--id", row["message_id"],
                           "--body-file", "-", "--full", body=row["body"])
        except Exception as exc:
            with db:
                db.execute("UPDATE outbox SET status='uncertain', receipt=? WHERE id=?",
                           (str(exc), row["id"]))
            log("Reply outcome uncertain; no automatic resend.")
        else:
            with db:
                db.execute("UPDATE outbox SET status='sent', receipt=? WHERE id=?",
                           (json.dumps(receipt, ensure_ascii=False), row["id"]))
                db.execute("UPDATE inbox SET handled=1 WHERE handle=? AND message_id=?",
                           (handle, row["message_id"]))
            log("Reply stored by Orca.")


def serve(db):
    with listener_lock(STATE / "listener.lock"):
        handle = verify_identity()
        binding = [WORKTREE, WORKTREE_ID, CAPTAIN]
        if get(db, "binding") not in (None, binding):
            raise RuntimeError("Configuration no longer matches the mailbox identity.")
        previous = get(db, "handle")
        if previous and previous != handle:
            raise RuntimeError("Terminal identity changed; use a fresh state directory and re-register.")
        if handle == CAPTAIN:
            raise RuntimeError("The bridge must not use the captain's identity.")
        try:
            put(db, "binding", binding)
            put(db, "handle", handle)
            put(db, "worktree", WORKTREE)
            put(db, "pid", os.getpid())
            with db:
                db.execute("UPDATE outbox SET status='uncertain' WHERE status IN ('sending','queued')")
            put(db, "state", "starting")
            register(db, handle)
            put(db, "state", "listening")
            delay = 3
            while True:
                try:
                    # Recheck the real context before any mailbox RPC.
                    if verify_identity() != handle:
                        raise RuntimeError("Terminal identity changed.")
                    put(db, "heartbeat", time.time())
                    # The bridge is the actual mailbox owner. Persist the peek
                    # first; consume only this terminal's own FIFO; persist all
                    # rows in case another message arrived between the calls.
                    peek = orca("orchestration", "check", "--peek", "--full")
                    rows = messages(peek)
                    if rows:
                        n = persist(db, handle, rows)
                        consumed = orca("orchestration", "check", "--full")
                        n += persist(db, handle, messages(consumed))
                        if n:
                            log(f"{n} local mailbox message(s) stored.")
                    flush_outbox(db, handle)
                    put(db, "error", None)
                    delay = 3
                except OrcaError as exc:
                    put(db, "error", str(exc))
                    log("Orca mailbox temporarily unavailable; backing off.")
                    delay = min(30, delay * 2)
                time.sleep(delay)
        finally:
            put(db, "state", "stopped")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["serve", "status", "pending", "reply", "mark", "outbox", "welcome"])
    parser.add_argument("--state-dir", required=True, type=Path)
    parser.add_argument("--id")
    parser.add_argument("--body-file")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    configure(args.state_dir)
    database = STATE / "bridge.sqlite3"
    if args.command != "serve" and not database.is_file():
        raise RuntimeError("No running or previously registered bridge in this directory.")
    db = connect(database)
    try:
        binding = [WORKTREE, WORKTREE_ID, CAPTAIN]
        old = get(db, "binding")
        if old is not None and old != binding:
            raise RuntimeError("Configuration no longer matches the mailbox identity.")
        if args.command != "serve" and old != binding:
            raise RuntimeError("No verified mailbox binding.")
        if args.command == "serve":
            serve(db)
            return
        handle = get(db, "handle")
        if args.command == "status":
            output = {key: get(db, key) for key in (
                "state", "handle", "worktree", "registration_status", "registration_id", "heartbeat", "error")}
            output["worktree_id"] = WORKTREE_ID
            output["captain"] = CAPTAIN
            output["pending"] = db.execute(
                "SELECT count(*) FROM inbox WHERE handle=? AND handled=0", (handle,)).fetchone()[0]
        elif args.command == "pending":
            output = [dict(row) for row in db.execute(
                "SELECT message_id,sender,subject,body,received FROM inbox WHERE handle=? AND handled=0 ORDER BY received", (handle,))]
        elif args.command == "outbox":
            output = [dict(row) for row in db.execute(
                "SELECT id,message_id,status,receipt FROM outbox WHERE handle=? ORDER BY created", (handle,))]
        elif args.command in ("welcome", "reply", "mark"):
            if get(db, "state") != "listening" or time.time() - get(db, "heartbeat", 0) > 60 or get(db, "error"):
                raise RuntimeError("Bridge is not healthy; do not modify or queue mail.")
            if args.command == "welcome":
                if not args.id:
                    parser.error("welcome requires --id")
                output = {"registered": accept_welcome(db, args.id), "state": "standby"}
            elif args.command == "reply":
                if not args.id or not args.body_file:
                    parser.error("reply requires --id and --body-file")
                body = sys.stdin.buffer.read().decode("utf-8") if args.body_file == "-" else Path(args.body_file).read_text(encoding="utf-8-sig")
                output = {"queued": queue_reply(db, args.id, body)}
            else:
                if not args.id:
                    parser.error("mark requires --id")
                with db:
                    affected = db.execute("UPDATE inbox SET handled=1 WHERE handle=? AND message_id=?", (handle, args.id)).rowcount
                output = {"handled": bool(affected)}
        print(json.dumps(output, ensure_ascii=False, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("Bridge stopped.")
    except Exception as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)

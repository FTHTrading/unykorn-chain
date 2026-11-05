#!/usr/bin/env python3
"""uny-heal: rail self-repair for the UnyKorn Chain Beta nodes.

Runs every 5 minutes from a systemd timer, as root. It repairs the failure that froze finality on
2026-11-04 (disk full -> empty db_version -> crash loop) and removes its cause (RocksDB write-ahead
logs that refill at about 1.62 GB/day per node and are only flushed by a restart; ADR-0007).

What it may do: write a missing db_version, restart one node, vacuum the journal, post a heartbeat
(https only, no redirects), and re-trigger the existing daily checkpoint job ONCE per failure. That job
(unykorn-checkpoint) signs and sends a Base mainnet transaction with its own key, so a re-trigger is a
new signed mainnet transaction; after one retry the healer only alerts until the unit is seen not
failed again. The healer itself holds no key and signs nothing.
What it never does: delete a database, read a keystore or node.key, change node flags, touch Besu or
the Apostle chain, or move money. Anything it cannot fix is reported, not attempted.

One run fits systemd TimeoutStartSec=600: short per-call timeouts, a run deadline after which the
remaining actions are skipped and reported, and a SIGTERM handler that starts any node this run stopped.
"""
import errno
import glob
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
import urllib.request

VERSION = "1.2.0"
RPC_NODE = "uny-rpc"
NODES = ("uny-validator@1", "uny-validator@2", "uny-validator@3", "uny-validator@4", RPC_NODE)
ROOT = "/var/lib/unykorn-uny"
SUB = "chains/unykorn_beta/db/full"
RPC_PORT = 9948
RPC_PORTS = {"uny-validator@1": 9944, "uny-validator@2": 9945, "uny-validator@3": 9946, "uny-validator@4": 9947,
             RPC_NODE: RPC_PORT}
# Guard state and events live on tmpfs: a full root disk must not stop the healer recording an emergency
# flush. Reboot clears them, and reboot also resets everything they count.
STATE_DIR = "/run/uny-heal"
CHECKPOINT_UNIT = "unykorn-checkpoint"

GB = 1024 ** 3
MB = 1024 ** 2
EXPECTED_DB_VERSION = "4"             # sc-client-db: 1..3 migrate the open db, 0 and >4 are refused
WAL_RESTART_BYTES = int(1.2 * GB)     # about 18 h of refill per node
WAL_EMERGENCY_BYTES = 200 * MB        # below this a restart frees too little to be worth it
FREE_EMERGENCY_BYTES = 3 * GB         # low: flush the rpc node first, quorum guard stays on
FREE_CRITICAL_BYTES = 1 * GB          # critical: quorum guard waived for a validator
FREE_REPAIR_MIN_BYTES = 500 * MB      # effectively full: no validator start, no repair
RESTART_COOLDOWN_S = 600
MAX_RESTARTS_PER_HOUR = 6
MAX_FLUSH_FAILS = 2                   # restarts that did not shrink a WAL before the node is left alone
MAX_REPAIR_ATTEMPTS = 3               # repairs that did not stick before the node is left alone
FLUSH_SHRINK_RATIO = 0.5
REQUIRED_PEERS = 8                    # GRANDPA set is 8 authorities; every local node sees 8 when all are up
MAX_FINALITY_LAG = 4
FINALITY_FRESH_S = 240                # moved on the previous run: anything newer than one timer period
FINALITY_STALL_S = 600
CRASH_LOOP_DELTA = 3
CRASH_LOOP_WINDOW_S = 3600
ALERT_REMINDER_S = 3600
CHECKPOINT_RETRY_S = 6 * 3600
EVENTS_MAX_BYTES = 1 * MB

# Time budget of one run. systemd kills the run at TimeoutStartSec=600. Worst case of the 2026-11-04
# shape (4 empty validators, low disk, checkpoint failed): 5x10 + 5x3 + 4x3 + 10 + 60 + 4x(30+45) + 15 + 5
# = 467 s of timeouts. Past RUN_DEADLINE_S no further action starts; the longest single one is 120 s.
RUN_DEADLINE_S = 400
SHOW_TIMEOUT_S = 10
LIST_TIMEOUT_S = 10
RPC_TIMEOUT_S = 3
STOP_TIMEOUT_S = 30
START_TIMEOUT_S = 45
RESTART_TIMEOUT_S = 120
VACUUM_TIMEOUT_S = 60
CHECKPOINT_START_TIMEOUT_S = 15       # --no-block: only queues the job, never waits for the mainnet tx
REPORT_TIMEOUT_S = 5
REPORT_HARD_S = 8                     # whole POST, where the platform has an interval timer

_NEEDS_RECORD = ("restart", "repair_version", "restart_failed_job")
_PLAIN_UNIT = re.compile(r"[A-Za-z][A-Za-z0-9_-]*(@[0-9]+)?")
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_NONBLOCK = getattr(os, "O_NONBLOCK", 0)


def _dir(node):
    return "rpc" if node == RPC_NODE else "v" + node.rsplit("@", 1)[1]


def wal_dir(node):
    return f"{ROOT}/{_dir(node)}/{SUB}"


def version_path(node):
    return f"{wal_dir(node)}/db_version"


# ---- decision logic: pure, no I/O ------------------------------------------------------------

def _known_nodes(snap):
    return {k: v for k, v in snap["nodes"].items() if k in NODES}


def _cap_left(st, now):
    return MAX_RESTARTS_PER_HOUR - len([t for t in st.get("restarts_last_hour", []) if now - t < 3600])


def _restart_delta(st, name, v, now):
    """Automatic restarts seen in the rolling window. A lower reading is a counter reset, not a crash."""
    seq = [n for t, n in st.get("restart_history", {}).get(name, []) if now - t < CRASH_LOOP_WINDOW_S]
    seen = st.get("restarts_seen", {})
    if name in seen:
        seq.append(seen[name])
    if v["restarts"] is not None:
        seq.append(v["restarts"])
    return sum(b - a for a, b in zip(seq, seq[1:]) if b > a)


def _enough_peers(p):
    return _num(p) and p >= REQUIRED_PEERS


def _quorum_ok(snap, nodes, st, now):
    """Taking one node down leaves finality safe. systemd's "active" alone does not mean rejoined."""
    return (all(v["active"] for v in nodes.values())
            and snap["peers"] is not None and snap["peers"] >= REQUIRED_PEERS
            # read_snapshot always sets rpc_peers, None when that node's own RPC did not answer healthy.
            and all(_enough_peers(v.get("rpc_peers", REQUIRED_PEERS)) for v in nodes.values())
            and not any(_restart_delta(st, k, v, now) >= 1 for k, v in nodes.items()))


def _finality_advancing(snap, st, now):
    best, fin, prev = snap["best"], snap["finalized"], st.get("finalized")
    if best is None or fin is None or best - fin > MAX_FINALITY_LAG:
        return False
    if prev is not None and fin > prev:
        return True
    return fin == prev and now - st.get("finalized_at", 0) < FINALITY_FRESH_S


def _flush_fails(st, name, wal):
    w = st.get("flush_watch", {}).get(name)
    if not w or wal < w["wal"] * FLUSH_SHRINK_RATIO:
        return 0
    return w["fails"] + (1 if w["pending"] else 0)


def _flushable(st, name, v):
    return v["active"] and v["version_size"] > 0 and _flush_fails(st, name, v["wal"]) < MAX_FLUSH_FAILS


def _largest_wal(nodes, st):
    live = [(v["wal"], k) for k, v in nodes.items() if _flushable(st, k, v)]
    return max(live) if live else (0, None)


def _alert(code, why, subject=""):
    a = {"kind": "alert", "code": code, "why": why}
    if subject:
        a["subject"] = subject
    return a


def _alert_key(a):
    return f"{a['code']}|{a.get('subject', '')}"


def _disk_alert(free):
    if free < FREE_REPAIR_MIN_BYTES:
        return _alert("disk_full", f"{free // MB} MB free")
    if free < FREE_CRITICAL_BYTES:
        return _alert("disk_critical", f"{free // MB} MB free")
    return _alert("disk_low", f"{free // MB} MB free")


def _low_disk_flush(free, nodes, st, guard, loopers):
    """The one node to flush on a low disk, or None. The rpc node first: it costs no authority."""
    label = "disk emergency" if free < FREE_CRITICAL_BYTES else "disk low"
    usable = {k: v for k, v in nodes.items()
              if k not in loopers and v["wal"] >= WAL_EMERGENCY_BYTES and _flushable(st, k, v)}
    if RPC_NODE in usable:
        return {"kind": "restart", "node": RPC_NODE, "why": f"{label}, wal {usable[RPC_NODE]['wal'] // MB} MB"}
    # A node start runs File::create(db_version) then write: at ENOSPC that is how the empty files got made.
    if free < FREE_REPAIR_MIN_BYTES or (free >= FREE_CRITICAL_BYTES and not guard) or not usable:
        return None
    size, big = max((v["wal"], k) for k, v in usable.items())
    return {"kind": "restart", "node": big, "why": f"{label}, wal {size // MB} MB"}


def _plan_repairs(empty, nodes, snap, st, guard, cooled, budget):
    """Actions and alerts for empty version files. Only ever from the known version, never a guess."""
    now, free = snap["at"], snap["free"]
    if snap.get("reference_version") != EXPECTED_DB_VERSION:
        return [], [_alert("no_version_reference", f"{len(empty)} empty, no healthy reference")]
    if free < FREE_REPAIR_MIN_BYTES:
        return [], []  # the disk alert and the flush cover it
    tries = st.get("repair_attempts", {})
    stuck = [k for k in empty if tries.get(k, 0) >= MAX_REPAIR_ATTEMPTS]
    alerts = [_alert("repair_not_sticking", ",".join(stuck), subject=",".join(stuck))] if stuck else []
    todo = [k for k in empty if k not in stuck]
    down = [k for k in todo if not nodes[k]["active"]]
    up = [k for k in todo if nodes[k]["active"]]
    picks = []
    if cooled and todo:
        if budget <= 0:
            alerts.append(_alert("repair_capped", f"{len(todo)} waiting, hourly cap reached"))
        elif down:
            picks = down[:budget]  # already out of quorum, so no extra authority is lost
        elif guard:
            picks = up[:1]
        else:
            alerts.append(_alert("repair_blocked", f"{len(up)} running with an empty file, quorum guard holds"))
    acts = [{"kind": "repair_version", "node": k, "version": EXPECTED_DB_VERSION, "why": "db_version empty"}
            for k in picks]
    return acts, alerts


def _all_actions(snap, st):
    """Everything this run wants, with every alert still in it."""
    now, free = snap["at"], snap["free"]
    nodes = _known_nodes(snap)
    fin, best, peers = snap["finalized"], snap["best"], snap["peers"]
    loopers = sorted(k for k, v in nodes.items() if _restart_delta(st, k, v, now) >= CRASH_LOOP_DELTA)
    guard = _quorum_ok(snap, nodes, st, now)
    cooled = now - st.get("last_restart_at", 0) >= RESTART_COOLDOWN_S
    budget = _cap_left(st, now)
    low = free < FREE_EMERGENCY_BYTES
    acts = [{"kind": "vacuum_journal", "why": f"{free // MB} MB free"}] if low else []
    alerts = []

    # 1. Empty version files.
    empty = sorted(k for k, v in nodes.items() if v["version_size"] == 0)
    repairs, repair_alerts = _plan_repairs(empty, nodes, snap, st, guard, cooled, budget) if empty else ([], [])
    acts += repairs
    alerts += repair_alerts

    # 2. Space. A flush in the same run as a repair would take a second node down.
    if low:
        alerts.append(_disk_alert(free))
        if not repairs and cooled and budget > 0:
            flush = _low_disk_flush(free, nodes, st, guard, loopers)
            if flush:
                acts.append(flush)
    elif not repairs:
        size, big = _largest_wal(nodes, st)
        if big and size >= WAL_RESTART_BYTES and guard and _finality_advancing(snap, st, now) and cooled:
            if budget > 0:
                acts.append({"kind": "restart", "node": big, "why": f"wal {size // MB} MB"})
            else:
                alerts.append(_alert("flush_capped", f"wal {size // MB} MB waiting, hourly cap reached"))

    # 3. The daily checkpoint job, the only other unit this healer starts. It signs and sends a Base mainnet
    # transaction and is not idempotent, so one retry per failure episode: the episode ends only when a later
    # run sees the unit not failed. The 6 h minimum between attempts still holds across episodes.
    if CHECKPOINT_UNIT in (snap.get("failed") or []):
        if st.get("checkpoint_retried"):
            alerts.append(_alert("checkpoint_failed", "daily checkpoint still failed after one retry, not retried "
                                 "again: each retry is a new signed mainnet transaction", subject=CHECKPOINT_UNIT))
        elif now - st.get("checkpoint_attempt_at", -CHECKPOINT_RETRY_S) >= CHECKPOINT_RETRY_S:
            acts.append({"kind": "restart_failed_job", "node": CHECKPOINT_UNIT, "why": "daily checkpoint failed"})
        else:
            alerts.append(_alert("checkpoint_failed", "daily checkpoint failed, retry waits for the 6 h minimum",
                                 subject=CHECKPOINT_UNIT))

    # 4. What it cannot fix: report, never touch the database.
    if peers is None or best is None or fin is None:
        alerts.append(_alert("rpc_unreachable", "rpc read failed, chain state unknown"))
    if loopers:
        alerts.append(_alert("crash_loop", ",".join(loopers), subject=",".join(loopers)))
    down = sorted(k for k, v in nodes.items() if not v["active"] and v["version_size"] != 0 and k not in loopers)
    if down:
        alerts.append(_alert("node_down", ",".join(down), subject=",".join(down)))
    finalized_at = st.get("finalized_at", now)
    if fin is not None and fin == st.get("finalized") and now - finalized_at >= FINALITY_STALL_S:
        alerts.append(_alert("finality_stalled", f"no progress for {(now - finalized_at) // 60} min"))
    useless = sorted(k for k, v in nodes.items() if _flush_fails(st, k, v["wal"]) >= MAX_FLUSH_FAILS)
    if useless:
        alerts.append(_alert("flush_ineffective", "restart did not shrink the wal: " + ",".join(useless),
                             subject=",".join(useless)))
    return acts + alerts


def decide(snap, st):
    """Return the actions for this run. Empty means nothing to do and nothing new to say: a standing
    alert is repeated only by the hourly reminder, and the heartbeat still carries the counts."""
    now = snap["at"]
    sent = st.get("alerts_sent", {})
    return [a for a in _all_actions(snap, st)
            if a["kind"] != "alert" or now - sent.get(_alert_key(a), -ALERT_REMINDER_S) >= ALERT_REMINDER_S]


def next_state(snap, st, actions):
    now = snap["at"]
    nodes = _known_nodes(snap)
    out = dict(st)
    if snap["finalized"] is not None and snap["finalized"] != st.get("finalized"):
        out["finalized"] = snap["finalized"]
        out["finalized_at"] = now

    recent = [t for t in st.get("restarts_last_hour", []) if now - t < 3600]
    bounced = [a for a in actions if a["kind"] in ("restart", "repair_version")]
    recent += [now] * len(bounced)
    if bounced:
        out["last_restart_at"] = now
    out["restarts_last_hour"] = recent

    seen = dict(st.get("restarts_seen", {}))
    history = {}
    for k, v in nodes.items():
        kept = [s for s in st.get("restart_history", {}).get(k, []) if now - s[0] < CRASH_LOOP_WINDOW_S]
        if v["restarts"] is not None:
            seen[k] = v["restarts"]
            kept = kept + [[now, v["restarts"]]]
        history[k] = kept
    out["restarts_seen"] = seen
    out["restart_history"] = history

    watch = {}
    for k, w in st.get("flush_watch", {}).items():
        if k in nodes and nodes[k]["wal"] >= w["wal"] * FLUSH_SHRINK_RATIO:
            watch[k] = {"wal": w["wal"], "fails": w["fails"] + (1 if w["pending"] else 0), "pending": False}
    for a in actions:
        if a["kind"] == "restart" and a["node"] in nodes:
            fails = watch.get(a["node"], {}).get("fails", 0)
            watch[a["node"]] = {"wal": nodes[a["node"]]["wal"], "fails": fails, "pending": True}
    out["flush_watch"] = watch

    tries = {k: n for k, n in st.get("repair_attempts", {}).items() if k in nodes and nodes[k]["version_size"] == 0}
    for a in actions:
        if a["kind"] == "repair_version":
            tries[a["node"]] = tries.get(a["node"], 0) + 1
    out["repair_attempts"] = tries

    sent = {k: t for k, t in st.get("alerts_sent", {}).items() if now - t < ALERT_REMINDER_S}
    for a in actions:
        if a["kind"] == "alert":
            sent[_alert_key(a)] = now
    out["alerts_sent"] = sent

    if any(a["kind"] == "restart_failed_job" for a in actions):
        out["checkpoint_attempt_at"] = now
        out["checkpoint_retried"] = True
    elif isinstance(snap.get("failed"), list) and snap.get("failed_ok", True) \
            and CHECKPOINT_UNIT not in snap["failed"]:
        # Seen not failed on a read that worked: the episode is over, the next failure may be retried once.
        out["checkpoint_retried"] = False
    return out


def heartbeat(snap, st, actions, version=VERSION):
    """What leaves the box. Counts and plain words only: no host names, paths or addresses."""
    nodes = snap["nodes"]
    beat = {
        "source": "rail",
        "healer": version,
        "at": snap["at"],
        "nodes_up": sum(1 for v in nodes.values() if v["active"]),
        "nodes_total": len(nodes),
        "peers": snap["peers"],
        "best": snap["best"],
        "finalized": snap["finalized"],
        "disk_free_gb": None if snap["free"] is None else round(snap["free"] / GB, 1),
        "wal_gb": round(sum(v["wal"] for v in nodes.values()) / GB, 2),
        "actions": [{"kind": a["kind"], "code": a.get("code"), "node": a.get("node"), "why": a.get("why"),
                     "rc": a.get("rc")} for a in actions],
    }
    if "failed" in snap:
        # Instance names can hold an address or a path (sshd@3-10.0.0.1:22-..., var-lib-x.mount).
        beat["failed"] = [n if _PLAIN_UNIT.fullmatch(n) else "other" for n in snap["failed"]]
    return beat


# ---- file safety -----------------------------------------------------------------------------

def _open_empty_version(path, flags, chown):
    """open() opener: checks the descriptor it will write through, so nothing can swap the file after."""
    fd = os.open(path, (flags & ~os.O_TRUNC & ~os.O_CREAT) | _O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size != 0 or info.st_nlink != 1:
            raise ValueError(f"refusing to write: not an empty regular file: {path}")
        # Owner before content: a node start reopens this file for writing, so a root-owned one still crashes it.
        if chown:
            shutil.chown(fd, "uny", "uny")
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o644)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _keep_empty_backup(path, stamp, chown):
    """Leave an empty file beside the original as evidence. O_EXCL never writes through a planted link."""
    try:
        fd = os.open(f"{path}.bak-{stamp}", os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NOFOLLOW, 0o644)
    except FileExistsError:
        return
    try:
        if chown:
            shutil.chown(fd, "uny", "uny")
    finally:
        os.close(fd)


def _sync_dir(path):
    try:
        fd = os.open(os.path.dirname(path) or ".", os.O_RDONLY)
    except OSError:
        return  # directories cannot be opened this way on Windows
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def write_version_file(path, version, stamp, chown=True):
    """Write db_version only if it is an empty regular file; keep an empty file beside it as evidence.

    Written in place: one digit into an empty file is either still empty or right, never wrong, and the
    inode keeps its owner. fsync before the node starts so power loss cannot bring back the empty file.
    """
    if version != EXPECTED_DB_VERSION:
        raise ValueError(f"refusing to write an unknown db version: {version!r}")
    info = os.lstat(path)
    if stat.S_ISLNK(info.st_mode):
        raise ValueError(f"refusing to follow a symlink: {path}")
    if not stat.S_ISREG(info.st_mode) or info.st_size != 0:
        raise ValueError(f"refusing to overwrite a non-empty version file: {path}")
    _keep_empty_backup(path, stamp, chown)
    with open(path, "w", opener=lambda p, flags: _open_empty_version(p, flags, chown)) as f:
        f.write(version)
        f.flush()
        os.fsync(f.fileno())
    _sync_dir(path)


def _is_empty_regular(path):
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and info.st_size == 0


# ---- reading the machine ---------------------------------------------------------------------

def _sh(*args, timeout=30):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


_rpc_port = RPC_PORT


def _rpc(method, params=None):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or []}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{_rpc_port}", body, {"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=RPC_TIMEOUT_S) as r:
        return json.load(r)["result"]


def _peers_at(port):
    """Peers one node reports about itself, or None if it does not answer or is still syncing."""
    global _rpc_port
    _rpc_port = port
    try:
        health = _rpc("system_health")
        return None if health.get("isSyncing") else health["peers"]
    except Exception:
        return None
    finally:
        _rpc_port = RPC_PORT


def _parse_show(stdout):
    """`systemctl show -p` lines as a dict. KEY=VALUE is what plain output prints. Bare values, the
    `--value` shape, are sorted by what they look like, because that order varies by systemd version."""
    props = {}
    for line in stdout.splitlines():
        key, sep, value = line.strip().partition("=")
        if sep:
            props[key] = value
        elif key.isascii() and key.isdigit():
            props.setdefault("NRestarts", key)
        elif key:
            props.setdefault("ActiveState", key)
    return props


def _read_unit(name):
    try:
        props = _parse_show(_sh("systemctl", "show", name, "-p", "ActiveState", "-p", "NRestarts",
                                timeout=SHOW_TIMEOUT_S).stdout)
    except Exception:
        return False, None
    raw = props.get("NRestarts", "")
    return props.get("ActiveState") == "active", int(raw) if raw.isascii() and raw.isdigit() else None


def _read_failed_units():
    """(names, read_ok). An unreadable list is [] for the heartbeat but never counts as "recovered"."""
    try:
        out = _sh("systemctl", "list-units", "--state=failed", "--no-legend", "--plain",
                  timeout=LIST_TIMEOUT_S).stdout
    except Exception:
        return [], False
    names = []
    for line in out.splitlines():
        fields = line.split()
        if fields:
            name = fields[0]
            names.append(name[:-len(".service")] if name.endswith(".service") else name)
    return names, True


def _read_version(path):
    """(size, text) of a version file. A link or a special file is neither read nor repaired; size -1."""
    try:
        info = os.lstat(path)
    except OSError:
        return -1, None
    if not stat.S_ISREG(info.st_mode):
        return -1, None
    if info.st_size == 0:
        return 0, None
    try:
        fd = os.open(path, os.O_RDONLY | _O_NOFOLLOW | _O_NONBLOCK)
    except OSError:
        return info.st_size, None
    try:
        raw = os.read(fd, 16)
    except OSError:
        return info.st_size, None
    finally:
        os.close(fd)
    try:
        text = raw.decode("ascii").strip()
    except UnicodeDecodeError:
        return info.st_size, None
    return info.st_size, text if text.isdigit() else None


def _wal_bytes(node):
    total = 0
    for p in glob.glob(f"{wal_dir(node)}/*.log"):
        try:
            total += os.lstat(p).st_size
        except OSError:
            pass  # rotated away during the scan
    return total


def read_snapshot():
    nodes, ref = {}, None
    for n in NODES:
        size, text = _read_version(version_path(n))
        if ref is None:
            ref = text
        active, restarts = _read_unit(n)
        nodes[n] = {"active": active, "version_size": size, "wal": _wal_bytes(n), "restarts": restarts,
                    "rpc_peers": _peers_at(RPC_PORTS[n])}
    du = shutil.disk_usage("/")
    best = finalized = peers = None
    try:
        peers = _rpc("system_health")["peers"]
        best = int(_rpc("chain_getHeader")["number"], 16)
        finalized = int(_rpc("chain_getHeader", [_rpc("chain_getFinalizedHead")])["number"], 16)
    except Exception:
        pass
    failed, failed_ok = _read_failed_units()
    return {"at": int(time.time()), "nodes": nodes, "free": du.free, "peers": peers, "best": best,
            "finalized": finalized, "reference_version": ref, "failed": failed, "failed_ok": failed_ok}


# ---- acting ----------------------------------------------------------------------------------

def _label(e):
    """A failure in plain words. Exception text can hold a path, so it is never used."""
    if isinstance(e, subprocess.TimeoutExpired):
        return "timeout"
    if isinstance(e, OSError) and e.errno in errno.errorcode:
        return errno.errorcode[e.errno]
    return type(e).__name__


def _run(a, *cmd, timeout):
    """Exit code of a command, 124 on timeout, 1 if it could not run. Never raises."""
    try:
        return _sh(*cmd, timeout=timeout).returncode
    except subprocess.TimeoutExpired as e:
        a["error"] = _label(e)
        return 124
    except Exception as e:
        a["error"] = _label(e)
        return 1


def _apply_repair(a, stamp):
    """Stop, write only if the file is still empty, and always start again: a stopped validator is the
    one outcome this must never leave behind."""
    node = a["node"]
    rc = 0
    _pending_start.add(node)  # before the stop: a stop that times out may still have stopped it
    try:
        rc = _run(a, "systemctl", "stop", node, timeout=STOP_TIMEOUT_S)
        if rc == 0:
            path = version_path(node)
            if _is_empty_regular(path):
                write_version_file(path, a["version"], stamp)
            else:
                a["why"] = "version file no longer empty, nothing written"
    except Exception as e:
        a["error"] = _label(e)
        rc = 1
    finally:
        if node in _pending_start:  # the SIGTERM handler may already have started it
            start_rc = _run(a, "systemctl", "start", node, timeout=START_TIMEOUT_S)
            if start_rc == 0:
                _pending_start.discard(node)
            a["rc"] = start_rc or rc
        else:
            a["rc"] = rc or 1


# Nodes this run stopped and has not started again. The SIGTERM handler starts them before exiting.
_pending_start = set()


def _on_sigterm(signum, frame):
    """systemd sends SIGTERM at TimeoutStartSec. A finally block does not run on a signal, so without
    this a validator stopped for repair would stay stopped."""
    for node in sorted(_pending_start):
        if node in NODES:
            try:
                _sh("systemctl", "start", node, timeout=START_TIMEOUT_S)
            except Exception:
                pass
        _pending_start.discard(node)
    raise SystemExit(128 + signum)


def _safe_log(log, a):
    try:
        log(a)
    except Exception:
        pass  # a full disk must not stop the flush that frees it


def _apply_one(a, stamp):
    kind, node = a["kind"], a.get("node")
    if kind == "repair_version":
        if node not in NODES:
            a.update(rc=1, error="unit not allowed")
        else:
            _apply_repair(a, stamp)
    elif kind == "restart":
        if node not in NODES:
            a.update(rc=1, error="unit not allowed")
        else:
            a["rc"] = _run(a, "systemctl", "restart", node, timeout=RESTART_TIMEOUT_S)
    elif kind == "restart_failed_job":
        if node != CHECKPOINT_UNIT:
            a.update(rc=1, error="unit not allowed")
        else:
            a["rc"] = _run(a, "systemctl", "start", "--no-block", f"{CHECKPOINT_UNIT}.service",
                           timeout=CHECKPOINT_START_TIMEOUT_S)
            if a["rc"] == 0:
                # --no-block: systemd accepted the job. Whether the checkpoint landed is read on a later run.
                a["why"] = f"{a['why']}; start queued, outcome not confirmed"
    elif kind == "vacuum_journal":
        a["rc"] = _run(a, "journalctl", "--vacuum-size=100M", timeout=VACUUM_TIMEOUT_S)


def apply(actions, log, deadline=None):
    """Run the actions in order. Past `deadline` (time.monotonic()) no further action starts."""
    stamp = time.strftime("%Y%m%d", time.gmtime())
    skipped = 0
    for a in list(actions):
        if a["kind"] != "alert" and deadline is not None and time.monotonic() >= deadline:
            a["skipped"] = "run deadline"
            skipped += 1
            _safe_log(log, a)
            continue
        try:
            _apply_one(a, stamp)
        except Exception as e:
            a.update(rc=1, error=_label(e))
        _safe_log(log, a)
        if a.get("rc"):
            alert = {"kind": "alert", "code": f"{a['kind']}_failed", "node": a.get("node"),
                     "why": f"exit code {a['rc']}, effect not confirmed"}
            actions.append(alert)
            _safe_log(log, alert)
    if skipped:
        alert = _alert("run_deadline", f"{skipped} action(s) skipped, run deadline of {RUN_DEADLINE_S} s reached; "
                                       "not attempted, next run decides again")
        actions.append(alert)
        _safe_log(log, alert)


# ---- state -----------------------------------------------------------------------------------

def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _nums(x):
    return isinstance(x, list) and all(_num(v) for v in x)


def _num_map(x):
    return isinstance(x, dict) and all(_num(v) for v in x.values())


def _valid_watch(w):
    return isinstance(w, dict) and _num(w.get("wal")) and _num(w.get("fails")) and isinstance(w.get("pending"), bool)


def _valid_state(st):
    if not isinstance(st, dict):
        return False
    if any(k in st and not _num(st[k]) for k in ("finalized_at", "last_restart_at", "checkpoint_attempt_at")):
        return False
    if st.get("finalized") is not None and not _num(st["finalized"]):
        return False
    if "checkpoint_retried" in st and not isinstance(st["checkpoint_retried"], bool):
        return False
    history = st.get("restart_history", {})
    watch = st.get("flush_watch", {})
    return (_nums(st.get("restarts_last_hour", []))
            and _num_map(st.get("restarts_seen", {}))
            and _num_map(st.get("alerts_sent", {}))
            and _num_map(st.get("repair_attempts", {}))
            and isinstance(history, dict)
            and all(isinstance(h, list) and all(_nums(s) and len(s) == 2 for s in h) for h in history.values())
            and isinstance(watch, dict)
            and all(_valid_watch(w) for w in watch.values()))


def _load_state(path, move_aside=True):
    """(state, was_bad). A bad file is moved aside so one broken write cannot keep the healer down."""
    try:
        with open(path, encoding="utf-8") as f:
            st = json.load(f)
    except FileNotFoundError:
        return {}, False
    except (OSError, ValueError):
        st = None
    if _valid_state(st):
        return st, False
    if move_aside:
        try:
            os.replace(path, f"{path}.bad")
        except OSError:
            pass
    return {}, True


def _save_state(path, st):
    tmp = f"{path}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(st, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        return False
    return True


def _log_event(events, at, a):
    try:
        if os.path.getsize(events) >= EVENTS_MAX_BYTES:
            os.replace(events, f"{events}.1")
    except OSError:
        pass
    with open(events, "a", encoding="utf-8") as f:
        f.write(json.dumps({"at": at, **a}) + "\n")


def _first_run(st, snap):
    if "finalized_at" not in st:
        st = {**st, "finalized": snap["finalized"], "finalized_at": snap["at"],
              "restarts_seen": {k: v["restarts"] for k, v in snap["nodes"].items() if v["restarts"] is not None}}
    if "checkpoint_retried" not in st and CHECKPOINT_UNIT in (snap.get("failed") or []):
        # No record survives a reboot or a reset, so whether this failure was already retried is unknown.
        # A retry is a signed mainnet transaction: assume it was, alert, and wait for the unit to recover.
        st = {**st, "checkpoint_retried": True}
    return st


class RedirectRefused(Exception):
    """A redirect would resend the bearer token to wherever the Location header points. No text: the
    label is the class name, so neither the token nor the target ever reaches a log."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RedirectRefused()


def _report_opener():
    # No redirects, and no proxy taken from the environment.
    return urllib.request.build_opener(_NoRedirect(), urllib.request.ProxyHandler({}))


class _HardTimeout(Exception):
    pass


def _alarm(signum, frame):
    raise _HardTimeout()


def _post(req):
    """POST through a no-redirect opener. The socket timeout bounds each read; where the platform has
    an interval timer and this is the main thread, REPORT_HARD_S also bounds the whole exchange."""
    urllib.request.install_opener(_report_opener())  # urlopen below uses it; tests patch urlopen
    timed = hasattr(signal, "setitimer") and threading.current_thread() is threading.main_thread()
    old = None
    if timed:
        old = signal.signal(signal.SIGALRM, _alarm)
        signal.setitimer(signal.ITIMER_REAL, REPORT_HARD_S)
    try:
        urllib.request.urlopen(req, timeout=REPORT_TIMEOUT_S).read()
    finally:
        if timed:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)


def _report(snap, st, actions):
    """Post and print the heartbeat. This is the one thing every run must do, so nothing here raises out."""
    try:
        snap = snap or {"at": int(time.time()), "nodes": {}, "free": None, "peers": None, "best": None,
                        "finalized": None}
        beat = heartbeat(snap, st, actions)
        url = os.environ.get("HEAL_REPORT_URL")
        token = os.environ.get("HEAL_REPORT_TOKEN")
        if url and token:
            if not url.lower().startswith("https://"):
                # The bearer token never travels in clear. The URL itself is not printed either.
                print("heartbeat not sent: report url is not https", file=sys.stderr)
            else:
                try:
                    req = urllib.request.Request(url, json.dumps(beat).encode(),
                                                 {"content-type": "application/json",
                                                  "authorization": f"Bearer {token}", "user-agent": "uny-heal"})
                    _post(req)
                except Exception as e:
                    print(f"heartbeat failed: {_label(e)}", file=sys.stderr)
        print(json.dumps(beat))
    except Exception as e:
        print(f"heartbeat failed: {_label(e)}", file=sys.stderr)


def main():
    state_file = f"{STATE_DIR}/state.json"
    events = f"{STATE_DIR}/events.jsonl"
    if "--dry-run" in sys.argv:
        st, _ = _load_state(state_file, move_aside=False)
        snap = read_snapshot()
        st = _first_run(st, snap)
        actions = decide(snap, st)
        print(json.dumps({"dry_run": True, "actions": actions, "beat": heartbeat(snap, st, actions)}, indent=1))
        return 0

    deadline = time.monotonic() + RUN_DEADLINE_S
    snap, st, actions = None, {}, []
    previous = _install_sigterm()
    try:
        try:
            os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
        except OSError:
            pass  # the save below fails too, and that is what stops the restarts
        st, was_bad = _load_state(state_file)
        snap = read_snapshot()
        st = _first_run(st, snap)
        if was_bad:
            st["last_restart_at"] = snap["at"]  # the guards are unknown, so the cooldown starts now
        actions = decide(snap, st)
        new_state = next_state(snap, st, actions)
        if was_bad:
            actions.insert(0, _alert("state_reset", "guard state unreadable, moved aside, started fresh"))
        # Intent first: if the restart hangs or the run dies, the guards have already counted it.
        if not _save_state(state_file, new_state):
            actions = [a for a in actions if a["kind"] not in _NEEDS_RECORD]
            actions.append(_alert("state_unwritable", "guard state not recorded, no restart this run"))
        apply(actions, lambda a: _log_event(events, snap["at"], a), deadline=deadline)
    except SystemExit:
        actions.append(_alert("healer_terminated", "stopped by SIGTERM, nodes it had stopped were started again"))
        raise
    except Exception as e:
        actions.append(_alert("healer_error", _label(e)))
    finally:
        _report(snap, st, actions)
        _restore_sigterm(previous)
    return 0


def _install_sigterm():
    try:
        return signal.signal(signal.SIGTERM, _on_sigterm)
    except (ValueError, OSError):
        return None  # not the main thread: nothing to install


def _restore_sigterm(previous):
    if previous is None:
        return
    try:
        signal.signal(signal.SIGTERM, previous)
    except (ValueError, OSError, TypeError):
        pass


if __name__ == "__main__":
    sys.exit(main())

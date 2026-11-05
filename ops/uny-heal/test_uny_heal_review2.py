#!/usr/bin/env python3
"""Second independent review (FORGE Phase 4) of uny_heal.py 1.1.0. Each test is a failure path the
first review and the fixer left open. All I/O mocked or in a temp dir; nothing touches a unit or network.
"""
import io
import json
import os
import shutil
import tempfile
import unittest
from collections import namedtuple
from unittest import mock

import uny_heal as h

GB = 1024 ** 3
MB = 1024 ** 2
NOW = 1_800_000_000
VALIDATORS = [n for n in h.NODES if n != "uny-rpc"]


def node(active=True, version_size=1, wal=100 * MB, restarts=0, rpc_peers=8):
    return {"active": active, "version_size": version_size, "wal": wal, "restarts": restarts,
            "rpc_peers": rpc_peers}


def snap(nodes=None, free=20 * GB, peers=8, best=1000, finalized=998, at=NOW, **kw):
    base = {k: node() for k in h.NODES}
    base.update(nodes or {})
    return {"at": at, "nodes": base, "free": free, "peers": peers, "best": best, "finalized": finalized,
            "reference_version": "4", **kw}


def state(**kw):
    s = {"last_restart_at": 0, "restarts_last_hour": [], "finalized": 990, "finalized_at": NOW - 300,
         "restarts_seen": {k: 0 for k in h.NODES}}
    s.update(kw)
    return s


class PeerCount(unittest.TestCase):
    """I-1. Brief P1 and section 7 say peers >= 8 is healthy; the guard demands exactly 8."""

    def test_ninth_peer_does_not_block_wal_flush(self):
        nodes = {k: node(wal=1300 * MB, rpc_peers=9) for k in h.NODES}
        acts = h.decide(snap(nodes=nodes, peers=9), state())
        self.assertIn("restart", [a["kind"] for a in acts],
                      "one extra peer (a 5th AWS node, any public peer on uny-rpc) disables every flush")


class ReportUrl(unittest.TestCase):
    """I-2. The bearer token must only ever go to an https URL."""

    def test_plain_http_url_is_never_posted(self):
        env = {"HEAL_REPORT_URL": "http://report.invalid/x", "HEAL_REPORT_TOKEN": "fake-marker-value"}
        with mock.patch.dict(os.environ, env), mock.patch.object(h.urllib.request, "urlopen") as up, \
                mock.patch("builtins.print"):
            h._report(snap(), {}, [])
        self.assertFalse(up.called, "bearer token sent in clear over http")


class RunBudget(unittest.TestCase):
    """I-3. Sum of every timeout one run can spend must fit TimeoutStartSec=600 with margin; past it
    systemd SIGTERMs the healer, the try/finally in _apply_repair does not run (no signal handler),
    and a validator stopped for repair is left stopped (next runs only raise node_down)."""

    def test_incident_run_fits_timeout_start_sec(self):
        spent = []
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)

        def sh(*args, timeout=30):
            spent.append(timeout)
            out = ""
            if args[:2] == ("systemctl", "show"):
                out = "NRestarts=0\nActiveState=activating\n" if args[2] in VALIDATORS else \
                      "NRestarts=0\nActiveState=active\n"
            if args[:2] == ("systemctl", "list-units"):
                out = "unykorn-checkpoint.service loaded failed failed UnyKorn checkpoint\n"
            return mock.Mock(returncode=0, stdout=out)

        def urlopen(req, timeout=None):
            spent.append(timeout)
            method = json.loads(req.data)["method"] if req.data and b"jsonrpc" in req.data else None
            res = {"system_health": {"peers": 4, "isSyncing": False}, "chain_getHeader": {"number": "0x64"},
                   "chain_getFinalizedHead": "0x01"}.get(method, {})
            return io.BytesIO(json.dumps({"result": res}).encode())

        Du = namedtuple("Du", "total used free")
        with mock.patch.object(h, "STATE_DIR", tmp), mock.patch.object(h, "_sh", sh), \
                mock.patch.object(h.urllib.request, "urlopen", urlopen), \
                mock.patch.object(h, "_read_version", lambda p: (1, "4") if "/rpc/" in p else (0, None)), \
                mock.patch.object(h, "_wal_bytes", lambda n: 300 * MB), \
                mock.patch.object(h.shutil, "disk_usage", lambda p: Du(100 * GB, 98 * GB, 2 * GB)), \
                mock.patch.object(h, "_is_empty_regular", lambda p: True), \
                mock.patch.object(h, "write_version_file", lambda *a, **k: None), \
                mock.patch.dict(os.environ, {"HEAL_REPORT_URL": "https://r.invalid", "HEAL_REPORT_TOKEN": "x"}), \
                mock.patch("builtins.print"):
            h.main()
        self.assertLessEqual(sum(spent), 540, f"worst case one run = {sum(spent)} s of timeouts")


class CheckpointRetry(unittest.TestCase):
    """I-4. checkpoint-base.mjs has no idempotency: it signs and sends a Base mainnet tx, then waits and
    posts to the desk. A failure after send (wait timeout, desk down) is retried every 6 h forever, each
    retry a new signed mainnet tx. One retry per failed daily run, not one per 6 h."""

    def test_no_second_retry_without_a_new_daily_run(self):
        st = state()
        fired = []
        for i in range(4):  # 0, 6, 12, 18 h: the unit stays failed, the daily timer has not fired again
            s = snap(at=NOW + i * h.CHECKPOINT_RETRY_S, finalized=998 + i, best=1000 + i,
                     failed=["unykorn-checkpoint"])
            acts = h.decide(s, st)
            fired += [a for a in acts if a["kind"] == "restart_failed_job"]
            st = h.next_state(s, st, acts)
        self.assertEqual(len(fired), 1, f"{len(fired)} mainnet checkpoint sends in 18 h from one failure")


if __name__ == "__main__":
    unittest.main()

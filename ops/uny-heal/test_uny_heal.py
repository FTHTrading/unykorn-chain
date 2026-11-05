#!/usr/bin/env python3
"""Tests for the rail healer's decision logic. Every test states a failure we refuse to repeat."""
import json
import os
import tempfile
import unittest

import uny_heal as h

GB = 1024 ** 3
MB = 1024 ** 2
NOW = 1_800_000_000


def node(active=True, version_size=1, wal=100 * MB, restarts=0):
    return {"active": active, "version_size": version_size, "wal": wal, "restarts": restarts}


def snap(nodes=None, free=20 * GB, peers=8, best=1000, finalized=998, reference="4"):
    base = {k: node() for k in h.NODES}
    base.update(nodes or {})
    return {"at": NOW, "nodes": base, "free": free, "peers": peers, "best": best,
            "finalized": finalized, "reference_version": reference}


def state(**kw):
    s = {"last_restart_at": 0, "restarts_last_hour": [], "finalized": 998, "finalized_at": NOW - 60,
         "restarts_seen": {}}
    s.update(kw)
    return s


def kinds(actions):
    return [a["kind"] for a in actions]


class Healthy(unittest.TestCase):
    def test_healthy_system_does_nothing(self):
        self.assertEqual(h.decide(snap(), state()), [])


class EmptyVersionFile(unittest.TestCase):
    """2026-11-04: disk full truncated db_version on four validators; a day of crash loops."""

    def test_all_empty_version_files_are_repaired_in_one_run(self):
        s = snap({f"uny-validator@{i}": node(active=False, version_size=0) for i in (1, 2, 3, 4)})
        acts = h.decide(s, state())
        self.assertEqual(kinds(acts), ["repair_version"] * 4)
        self.assertEqual(acts[0]["version"], "4")

    def test_never_guesses_a_version_when_no_healthy_reference_exists(self):
        s = snap({f"uny-validator@{i}": node(version_size=0) for i in (1, 2, 3, 4)}, reference=None)
        self.assertEqual(kinds(h.decide(s, state())), ["alert"])
        self.assertIn("no_version_reference", h.decide(s, state())[0]["code"])

    def test_non_numeric_reference_is_refused(self):
        s = snap({"uny-validator@1": node(version_size=0)}, reference="garbage")
        self.assertEqual(kinds(h.decide(s, state())), ["alert"])

    def test_repair_waits_for_disk_when_nearly_full(self):
        s = snap({"uny-validator@1": node(version_size=0)}, free=200 * MB)
        self.assertNotIn("repair_version", kinds(h.decide(s, state())))
        self.assertIn("vacuum_journal", kinds(h.decide(s, state())))


class WalFlush(unittest.TestCase):
    """The WAL refills at 1.62 GB/day per node; a restart flushes it. This is what filled the disk."""

    def test_large_wal_restarts_the_largest_node_only(self):
        s = snap({"uny-validator@2": node(wal=int(1.3 * GB)), "uny-validator@3": node(wal=int(1.5 * GB))})
        acts = h.decide(s, state())
        self.assertEqual(kinds(acts), ["restart"])
        self.assertEqual(acts[0]["node"], "uny-validator@3")

    def test_no_routine_restart_while_another_node_is_down(self):
        s = snap({"uny-validator@1": node(active=False), "uny-validator@2": node(wal=2 * GB)})
        self.assertNotIn("restart", kinds(h.decide(s, state())))

    def test_no_routine_restart_when_peers_are_short(self):
        self.assertNotIn("restart", kinds(h.decide(snap({"uny-validator@2": node(wal=2 * GB)}, peers=5), state())))

    def test_no_routine_restart_while_finality_is_behind(self):
        s = snap({"uny-validator@2": node(wal=2 * GB)}, best=1000, finalized=900)
        self.assertNotIn("restart", kinds(h.decide(s, state())))

    def test_cooldown_blocks_a_second_routine_restart(self):
        s = snap({"uny-validator@2": node(wal=2 * GB)})
        self.assertEqual(h.decide(s, state(last_restart_at=NOW - 60)), [])

    def test_hourly_cap_blocks_a_restart_storm(self):
        s = snap({"uny-validator@2": node(wal=2 * GB)})
        cap = [NOW - 3000 + i for i in range(h.MAX_RESTARTS_PER_HOUR)]
        self.assertNotIn("restart", kinds(h.decide(s, state(restarts_last_hour=cap))))


class DiskEmergency(unittest.TestCase):
    def test_emergency_restarts_largest_wal_even_with_a_node_down(self):
        s = snap({"uny-validator@1": node(active=False), "uny-rpc": node(wal=int(0.9 * GB))}, free=int(1.5 * GB))
        acts = h.decide(s, state())
        self.assertIn("vacuum_journal", kinds(acts))
        self.assertEqual([a["node"] for a in acts if a["kind"] == "restart"], ["uny-rpc"])

    def test_emergency_ignores_small_wal(self):
        s = snap(free=int(1.5 * GB))
        self.assertEqual(kinds(h.decide(s, state())), ["vacuum_journal", "alert"])

    def test_emergency_still_respects_the_hourly_cap(self):
        cap = [NOW - 3000 + i for i in range(h.MAX_RESTARTS_PER_HOUR)]
        s = snap({"uny-rpc": node(wal=2 * GB)}, free=int(1.5 * GB))
        self.assertNotIn("restart", kinds(h.decide(s, state(restarts_last_hour=cap))))


class Alerts(unittest.TestCase):
    def test_finality_stall_alerts_without_touching_anything(self):
        s = snap(finalized=500, best=1000)
        acts = h.decide(s, state(finalized=500, finalized_at=NOW - 700))
        self.assertEqual(kinds(acts), ["alert"])
        self.assertEqual(acts[0]["code"], "finality_stalled")

    def test_crash_loop_with_unknown_cause_alerts_and_does_not_touch_the_database(self):
        s = snap({"uny-validator@1": node(active=False, restarts=50)})
        acts = h.decide(s, state(restarts_seen={"uny-validator@1": 10}))
        self.assertEqual(kinds(acts), ["alert"])
        self.assertEqual(acts[0]["code"], "crash_loop")


class SafeFiles(unittest.TestCase):
    def test_version_write_keeps_a_backup_and_writes_exact_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "db_version")
            open(path, "w").close()
            h.write_version_file(path, "4", stamp="20261105", chown=False)
            self.assertEqual(open(path).read(), "4")
            self.assertEqual(os.path.getsize(path + ".bak-20261105"), 0)

    def test_version_write_refuses_a_file_that_is_not_empty(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "db_version")
            with open(path, "w") as f:
                f.write("3")
            with self.assertRaises(ValueError):
                h.write_version_file(path, "4", stamp="x", chown=False)
            self.assertEqual(open(path).read(), "3")

    def test_paths_never_reach_keys(self):
        for n in h.NODES:
            self.assertNotIn("keystore", h.version_path(n))
            self.assertNotIn("node.key", h.version_path(n))
        self.assertNotIn("keystore", h.wal_dir("uny-rpc"))


class Heartbeat(unittest.TestCase):
    def test_heartbeat_has_no_host_names_paths_or_addresses(self):
        beat = h.heartbeat(snap(), state(), [], version="t")
        text = json.dumps(beat)
        for banned in ("100.81", "129.213", "/var/lib", "unykorn-rail", "ubuntu"):
            self.assertNotIn(banned, text)
        self.assertEqual(beat["nodes_up"], 5)
        self.assertEqual(beat["nodes_total"], 5)

    def test_heartbeat_reports_actions_in_plain_words(self):
        beat = h.heartbeat(snap(), state(), [{"kind": "restart", "node": "uny-validator@2", "why": "wal 1.5 GB"}], "t")
        self.assertEqual(beat["actions"][0]["kind"], "restart")


class StateUpdate(unittest.TestCase):
    def test_finality_clock_moves_only_when_finality_moves(self):
        s0 = state(finalized=998, finalized_at=NOW - 500)
        self.assertEqual(h.next_state(snap(finalized=998), s0, [])["finalized_at"], NOW - 500)
        self.assertEqual(h.next_state(snap(finalized=999), s0, [])["finalized_at"], NOW)

    def test_restart_is_counted_and_old_ones_age_out(self):
        s0 = state(restarts_last_hour=[NOW - 4000, NOW - 100])
        s1 = h.next_state(snap(), s0, [{"kind": "restart", "node": "uny-rpc", "why": "x"}])
        self.assertEqual(s1["restarts_last_hour"], [NOW - 100, NOW])
        self.assertEqual(s1["last_restart_at"], NOW)


if __name__ == "__main__":
    unittest.main()

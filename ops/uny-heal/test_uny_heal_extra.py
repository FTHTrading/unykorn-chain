#!/usr/bin/env python3
"""Fixer's tests for uny_heal.py: the failed-unit feature, and failure paths the review tests leave open.

All I/O is mocked or in a temp dir. Nothing touches a real unit, a real node, or the network.
"""
import errno
import io
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

import uny_heal as h

GB = 1024 ** 3
MB = 1024 ** 2
NOW = 1_800_000_000
VALIDATORS = [n for n in h.NODES if n != "uny-rpc"]
FORBIDDEN_UNITS = ("apostle-chain", "unykorn-chain@1", "unykorn-chain@2", "unykorn-chain@")


def node(active=True, version_size=1, wal=100 * MB, restarts=0, **kw):
    return {"active": active, "version_size": version_size, "wal": wal, "restarts": restarts, **kw}


def snap(nodes=None, free=20 * GB, peers=8, best=1000, finalized=998, reference="4", at=NOW, **kw):
    base = {k: node() for k in h.NODES}
    base.update(nodes or {})
    return {"at": at, "nodes": base, "free": free, "peers": peers, "best": best, "finalized": finalized,
            "reference_version": reference, **kw}


def state(**kw):
    s = {"last_restart_at": 0, "restarts_last_hour": [], "finalized": 998, "finalized_at": NOW - 60,
         "restarts_seen": {}}
    s.update(kw)
    return s


def kinds(actions):
    return [a["kind"] for a in actions]


def restarted(actions):
    return [a["node"] for a in actions if a["kind"] == "restart"]


def codes(actions):
    return [a.get("code") for a in actions if a["kind"] == "alert"]


def done(rc=0, stdout=""):
    return subprocess.CompletedProcess(args=[], returncode=rc, stdout=stdout, stderr="")


class Shell:
    """Stands in for h._sh. Real systemd 255 output shapes; `rc` and `raises` are keyed by verb."""

    def __init__(self, show="ActiveState=active\nNRestarts=0\n", failed="", rc=None, raises=None):
        self.calls, self.show, self.failed, self.rc, self.raises = [], show, failed, rc or {}, raises or {}

    def __call__(self, *args, timeout=30):
        self.calls.append(args)
        verb = args[1] if args[0] == "systemctl" else args[0]
        if verb in self.raises:
            raise self.raises[verb]
        if verb == "show":
            return done(stdout=self.show)
        if verb == "list-units":
            return done(stdout=self.failed)
        return done(rc=self.rc.get(verb, 0))

    def verbs(self, verb):
        return [c for c in self.calls if c[0] == "systemctl" and c[1] == verb]


def fake_rpc(method, params=None):
    return {"system_health": {"peers": 8, "isSyncing": False}, "chain_getHeader": {"number": "0x64"},
            "chain_getFinalizedHead": "0xabc"}[method]


class TreeCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        p = mock.patch.object(h, "ROOT", self._tmp.name.replace("\\", "/"))
        p.start()
        self.addCleanup(p.stop)
        for n in h.NODES:
            os.makedirs(h.wal_dir(n), exist_ok=True)
            with open(h.version_path(n), "wb") as f:
                f.write(b"4")

    def snapshot(self, sh, rpc=fake_rpc):
        with mock.patch.object(h, "_sh", sh), mock.patch.object(h, "_rpc", rpc):
            return h.read_snapshot()


class MainCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.state_dir = os.path.join(self._tmp.name, "st")
        os.makedirs(self.state_dir)
        self.state_file = os.path.join(self.state_dir, "state.json")
        self.printed = []
        env = {k: v for k, v in os.environ.items() if not k.startswith("HEAL_")}
        for p in (mock.patch.object(h, "STATE_DIR", self.state_dir), mock.patch.dict(os.environ, env, clear=True),
                  mock.patch("sys.argv", ["uny_heal.py"]),
                  mock.patch("builtins.print", side_effect=lambda *a, **k: self.printed.append(a))):
            p.start()
            self.addCleanup(p.stop)

    def run_main(self, s, sh=None):
        sh = sh or Shell()
        with mock.patch.object(h, "read_snapshot", return_value=s), mock.patch.object(h, "_sh", sh):
            return h.main(), sh

    def last_beat(self):
        return json.loads(self.printed[-1][0])


# ---- C-1: the real output shape, not the one the review fixture scripts ---------------------------

class SystemctlShow(TreeCase):
    def test_key_value_output_reads_active(self):
        s = self.snapshot(Shell(show="NRestarts=0\nActiveState=active\n"))
        self.assertTrue(s["nodes"]["uny-rpc"]["active"])
        self.assertEqual(s["nodes"]["uny-rpc"]["restarts"], 0)

    def test_key_value_order_does_not_matter(self):
        s = self.snapshot(Shell(show="ActiveState=activating\nNRestarts=37\n"))
        self.assertFalse(s["nodes"]["uny-rpc"]["active"])
        self.assertEqual(s["nodes"]["uny-rpc"]["restarts"], 37)

    def test_value_flag_is_not_used(self):
        sh = Shell()
        self.snapshot(sh)
        shows = sh.verbs("show")
        self.assertEqual(len(shows), len(h.NODES))
        for c in shows:
            self.assertNotIn("--value", c)

    def test_unreadable_unit_is_not_active_and_has_no_counter(self):
        s = self.snapshot(Shell(raises={"show": subprocess.TimeoutExpired("systemctl", 30)}))
        self.assertFalse(s["nodes"]["uny-rpc"]["active"])
        self.assertIsNone(s["nodes"]["uny-rpc"]["restarts"])


# ---- C-2: each validator's own RPC ---------------------------------------------------------------

class PerNodeRpc(TreeCase):
    def run_with_urlopen(self, peers_by_port):
        seen = []

        def urlopen(req, timeout=None):
            port = int(req.full_url.rsplit(":", 1)[1])
            method = json.loads(req.data)["method"]
            seen.append((port, method))
            if port not in peers_by_port:
                raise OSError("refused")
            result = {"system_health": {"peers": peers_by_port[port], "isSyncing": False},
                      "chain_getHeader": {"number": "0x64"}, "chain_getFinalizedHead": "0xabc"}[method]
            return io.BytesIO(json.dumps({"result": result}).encode())

        with mock.patch.object(h, "_sh", Shell()), mock.patch.object(h.urllib.request, "urlopen", urlopen):
            return h.read_snapshot(), seen

    def test_every_local_rpc_port_is_read(self):
        ports = {9944: 8, 9945: 8, 9946: 8, 9947: 8, 9948: 8}
        s, seen = self.run_with_urlopen(ports)
        self.assertEqual({p for p, m in seen if m == "system_health"}, set(ports))
        self.assertEqual(s["peers"], 8)
        self.assertEqual(s["nodes"]["uny-validator@3"]["rpc_peers"], 8)

    def test_a_validator_with_a_dead_rpc_reads_as_none(self):
        s, _ = self.run_with_urlopen({9944: 8, 9945: 8, 9947: 8, 9948: 8})
        self.assertIsNone(s["nodes"]["uny-validator@3"]["rpc_peers"])
        self.assertEqual(s["peers"], 8)

    def test_a_validator_with_a_dead_rpc_blocks_the_flush(self):
        s = snap({"uny-validator@1": node(rpc_peers=None), "uny-validator@2": node(wal=2 * GB)})
        self.assertEqual(restarted(h.decide(s, state())), [])

    def test_a_validator_seeing_seven_peers_blocks_the_flush(self):
        s = snap({"uny-validator@1": node(rpc_peers=7), "uny-validator@2": node(wal=2 * GB)})
        self.assertEqual(restarted(h.decide(s, state())), [])

    def test_all_eight_on_every_node_allows_the_flush(self):
        nodes = {k: node(rpc_peers=8) for k in h.NODES}
        nodes["uny-validator@2"] = node(wal=2 * GB, rpc_peers=8)
        self.assertEqual(restarted(h.decide(snap(nodes), state())), ["uny-validator@2"])

    def test_a_syncing_validator_is_not_healthy(self):
        def rpc(method, params=None):
            return {**fake_rpc(method, params), "isSyncing": True} if method == "system_health" \
                else fake_rpc(method, params)

        s = self.snapshot(Shell(), rpc=rpc)
        self.assertIsNone(s["nodes"]["uny-validator@1"]["rpc_peers"])


# ---- I-1: the tiers -------------------------------------------------------------------------------

class DiskTiers(unittest.TestCase):
    def test_under_3_gib_a_healthy_validator_flush_keeps_the_guard_and_is_not_an_emergency(self):
        acts = h.decide(snap({"uny-validator@2": node(wal=int(1.1 * GB))}, free=int(2.5 * GB)), state())
        self.assertEqual(restarted(acts), ["uny-validator@2"])
        self.assertNotIn("emergency", [a for a in acts if a["kind"] == "restart"][0]["why"])
        self.assertIn("disk_low", codes(acts))

    def test_under_1_gib_the_guard_is_waived_for_a_validator(self):
        acts = h.decide(snap({"uny-validator@1": node(active=False), "uny-validator@2": node(wal=int(1.1 * GB))},
                             free=800 * MB), state())
        self.assertEqual(restarted(acts), ["uny-validator@2"])
        self.assertIn("emergency", [a for a in acts if a["kind"] == "restart"][0]["why"])
        self.assertIn("disk_critical", codes(acts))

    def test_effectively_full_no_validator_is_restarted_even_with_no_rpc_flush_available(self):
        acts = h.decide(snap({"uny-validator@2": node(wal=int(1.1 * GB))}, free=100 * MB), state())
        self.assertEqual(restarted(acts), [])
        self.assertIn("disk_full", codes(acts))
        self.assertIn("vacuum_journal", kinds(acts))

    def test_each_tier_raises_its_alert_even_when_a_flush_goes_ahead(self):
        acts = h.decide(snap({"uny-rpc": node(wal=int(0.6 * GB))}, free=int(2.5 * GB)), state())
        self.assertEqual(restarted(acts), ["uny-rpc"])
        self.assertIn("disk_low", codes(acts))

    def test_entering_a_lower_tier_alerts_again_inside_the_hour(self):
        s1 = snap(free=int(2.5 * GB))
        st = h.next_state(s1, state(), h.decide(s1, state()))
        s2 = snap(free=800 * MB, at=NOW + 300)
        self.assertIn("disk_critical", codes(h.decide(s2, st)))

    def test_the_cooldown_applies_to_the_low_disk_flush(self):
        s = snap({"uny-rpc": node(wal=int(0.6 * GB))}, free=int(2.5 * GB))
        self.assertEqual(restarted(h.decide(s, state(last_restart_at=NOW - 60))), [])

    def test_a_low_disk_repair_also_vacuums(self):
        acts = h.decide(snap({"uny-validator@1": node(active=False, version_size=0)}, free=int(2.5 * GB)), state())
        self.assertIn("vacuum_journal", kinds(acts))
        self.assertIn("repair_version", kinds(acts))

    def test_vacuum_never_goes_below_100m(self):
        sh = Shell()
        with mock.patch.object(h, "_sh", sh):
            h.apply([{"kind": "vacuum_journal", "why": "x"}], lambda a: None)
        self.assertEqual(sh.calls, [("journalctl", "--vacuum-size=100M")])


# ---- I-2 ------------------------------------------------------------------------------------------

class RpcUnreachable(unittest.TestCase):
    def test_each_missing_field_alone_raises_rpc_unreachable(self):
        for field in ("peers", "best", "finalized"):
            with self.subTest(field=field):
                self.assertIn("rpc_unreachable", codes(h.decide(snap(**{field: None}), state())))

    def test_next_state_keeps_the_last_known_finalized(self):
        s1 = h.next_state(snap(finalized=None, best=None), state(finalized=998, finalized_at=NOW - 100), [])
        self.assertEqual((s1["finalized"], s1["finalized_at"]), (998, NOW - 100))


# ---- I-4 ------------------------------------------------------------------------------------------

class Storms(unittest.TestCase):
    def test_cap_alerts_and_still_blocks_the_restart(self):
        # test_uny_heal.test_hourly_cap_blocks_a_restart_storm asks for [] on these inputs; I-4 forbids the silence.
        cap = [NOW - 3000 + i for i in range(h.MAX_RESTARTS_PER_HOUR)]
        acts = h.decide(snap({"uny-validator@2": node(wal=2 * GB)}), state(restarts_last_hour=cap))
        self.assertEqual(restarted(acts), [])
        self.assertIn("flush_capped", codes(acts))

    def test_a_wal_that_does_not_shrink_alerts_and_stops(self):
        st, seen, count = state(finalized=None, finalized_at=NOW), [], 0
        for i in range(36):
            s = snap({"uny-validator@2": node(wal=2 * GB)}, finalized=998 + i, best=1000 + i, at=NOW + i * 300)
            acts = h.decide(s, st)
            seen += codes(acts)
            count += len(restarted(acts))
            st = h.next_state(s, st, acts)
        self.assertIn("flush_ineffective", seen)
        self.assertEqual(count, h.MAX_FLUSH_FAILS)

    def test_a_wal_that_shrinks_clears_the_counter(self):
        s = snap({"uny-validator@2": node(wal=2 * GB)})
        st = h.next_state(s, state(), h.decide(s, state()))
        self.assertIn("uny-validator@2", st["flush_watch"])
        s2 = snap({"uny-validator@2": node(wal=10 * MB)}, finalized=999, best=1001, at=NOW + 300)
        self.assertNotIn("uny-validator@2", h.next_state(s2, st, [])["flush_watch"])

    def test_a_repair_that_does_not_stick_alerts(self):
        st, seen = state(), []
        for i in range(36):
            s = snap({"uny-validator@1": node(active=False, version_size=0)}, finalized=998 + i, best=1000 + i,
                     at=NOW + i * 300)
            acts = h.decide(s, st)
            seen += codes(acts)
            st = h.next_state(s, st, acts)
        self.assertIn("repair_not_sticking", seen)

    def test_four_repairs_count_four_times_against_the_cap(self):
        s = snap({f"uny-validator@{i}": node(active=False, version_size=0) for i in (1, 2, 3, 4)})
        acts = h.decide(s, state())
        self.assertEqual(len(h.next_state(s, state(), acts)["restarts_last_hour"]), 4)

    def test_inactive_repairs_do_not_exceed_what_is_left_of_the_cap(self):
        cap = [NOW - 3000 + i for i in range(h.MAX_RESTARTS_PER_HOUR - 1)]
        s = snap({f"uny-validator@{i}": node(active=False, version_size=0) for i in (1, 2, 3, 4)})
        self.assertEqual(kinds(h.decide(s, state(restarts_last_hour=cap))).count("repair_version"), 1)

    def test_an_active_node_is_not_repaired_alongside_inactive_ones(self):
        s = snap({"uny-validator@1": node(active=False, version_size=0), "uny-validator@2": node(version_size=0)})
        self.assertEqual([a["node"] for a in h.decide(s, state()) if a["kind"] == "repair_version"],
                         ["uny-validator@1"])


# ---- I-5, I-6, M-2, M-4: main ----------------------------------------------------------------------

class GuardStateLocation(unittest.TestCase):
    def test_state_lives_in_tmpfs_by_default(self):
        self.assertEqual(h.STATE_DIR, "/run/uny-heal")


class MainFlow(MainCase):
    def big(self, at=NOW):
        return snap({"uny-validator@2": node(wal=2 * GB)}, at=at)

    def test_intent_is_on_disk_before_the_restart_runs(self):
        seen = {}

        class Peek(Shell):
            def __call__(inner, *args, timeout=30):
                if args[:2] == ("systemctl", "restart"):
                    with open(self.state_file) as f:
                        seen.update(json.load(f))
                return super().__call__(*args, timeout=timeout)

        self.run_main(self.big(), Peek())
        self.assertEqual(seen.get("last_restart_at"), NOW)

    def test_no_restart_when_intent_cannot_be_recorded(self):
        sh = Shell()
        with mock.patch.object(h.json, "dump", side_effect=OSError(errno.ENOSPC, "No space left")):
            self.run_main(self.big(), sh)
        self.assertEqual(sh.verbs("restart"), [])
        self.assertIn("state_unwritable", [a["code"] for a in self.last_beat()["actions"]])

    def test_a_vacuum_still_runs_when_intent_cannot_be_recorded(self):
        sh = Shell()
        with mock.patch.object(h.json, "dump", side_effect=OSError(errno.ENOSPC, "No space left")):
            self.run_main(snap(free=int(2.5 * GB)), sh)
        self.assertEqual(sh.calls, [("journalctl", "--vacuum-size=100M")])

    def test_heartbeat_goes_out_when_decide_itself_raises(self):
        with mock.patch.dict(os.environ, {"HEAL_REPORT_URL": "https://report.invalid/x", "HEAL_REPORT_TOKEN": "t"}), \
                mock.patch.object(h.urllib.request, "urlopen") as post, \
                mock.patch.object(h, "decide", side_effect=RuntimeError("/var/lib/secret-path")):
            rc, _ = self.run_main(self.big())
        self.assertEqual(rc, 0)
        self.assertEqual(post.call_count, 1)
        body = post.call_args[0][0].data.decode()
        self.assertIn("healer_error", body)
        self.assertNotIn("/var/lib", body)

    def test_heartbeat_goes_out_when_the_snapshot_itself_raises(self):
        with mock.patch.dict(os.environ, {"HEAL_REPORT_URL": "https://report.invalid/x", "HEAL_REPORT_TOKEN": "t"}), \
                mock.patch.object(h.urllib.request, "urlopen") as post, \
                mock.patch.object(h, "read_snapshot", side_effect=RuntimeError("boom")):
            self.assertEqual(h.main(), 0)
        self.assertEqual(post.call_count, 1)

    def test_bad_state_is_moved_aside_and_reported(self):
        with open(self.state_file, "w") as f:
            f.write('{"finalized": 99')
        self.run_main(snap())
        self.assertIn("state_reset", [a["code"] for a in self.last_beat()["actions"]])
        with open(self.state_file + ".bad") as f:
            self.assertEqual(f.read(), '{"finalized": 99')
        with open(self.state_file) as f:
            self.assertIsInstance(json.load(f), dict)

    def test_bad_state_does_not_allow_a_restart_on_the_same_run(self):
        with open(self.state_file, "w") as f:
            f.write("[]")
        _, sh = self.run_main(self.big())
        self.assertEqual(sh.verbs("restart"), [], "the guards are unknown, so the cooldown starts now")

    def test_nested_garbage_in_state_is_rejected(self):
        for bad in ({"restarts_seen": {"uny-rpc": "x"}}, {"alerts_sent": {"a": None}},
                    {"restart_history": {"uny-rpc": [["a", "b"]]}}, {"flush_watch": {"uny-rpc": {"wal": "x"}}},
                    {"repair_attempts": {"uny-rpc": None}}, {"finalized_at": True}):
            with self.subTest(bad=bad):
                self.assertFalse(h._valid_state(bad))

    def test_real_next_state_output_is_valid_on_reload(self):
        s = snap({"uny-validator@1": node(active=False, version_size=0)}, failed=["unykorn-checkpoint"])
        out = h.next_state(s, state(), h.decide(s, state()))
        self.assertTrue(h._valid_state(json.loads(json.dumps(out))), out)

    def test_alert_repeats_only_on_the_hourly_reminder(self):
        st = state(finalized=500, finalized_at=NOW - 700)
        fired = []
        for i in range(25):
            s = snap(finalized=500, best=1000, at=NOW + i * 300)
            acts = h.decide(s, st)
            if "finality_stalled" in codes(acts):
                fired.append(i)
            st = h.next_state(s, st, acts)
        self.assertEqual(fired, [0, 12, 24])

    def test_a_different_subject_alerts_inside_the_hour(self):
        s1 = snap({"uny-validator@1": node(active=False)})
        st = h.next_state(s1, state(), h.decide(s1, state()))
        s2 = snap({"uny-validator@1": node(active=False), "uny-validator@2": node(active=False)}, at=NOW + 300,
                  finalized=999, best=1001)
        self.assertIn("node_down", codes(h.decide(s2, st)))

    def test_dry_run_does_not_move_a_bad_state_file_or_run_anything(self):
        with open(self.state_file, "w") as f:
            f.write("[]")
        with mock.patch("sys.argv", ["uny_heal.py", "--dry-run"]):
            _, sh = self.run_main(self.big())
        self.assertEqual(sh.calls, [])
        self.assertEqual(sorted(os.listdir(self.state_dir)), ["state.json"])

    def test_events_rotate_at_the_limit(self):
        events = os.path.join(self.state_dir, "events.jsonl")
        with open(events, "w") as f:
            f.write("x" * (h.EVENTS_MAX_BYTES + 1))
        self.run_main(snap(free=int(2.5 * GB)))
        self.assertLess(os.path.getsize(events), h.EVENTS_MAX_BYTES)
        self.assertGreater(os.path.getsize(events), 0)
        self.assertGreater(os.path.getsize(events + ".1"), h.EVENTS_MAX_BYTES)

    def test_events_limit_is_about_a_megabyte(self):
        self.assertEqual(h.EVENTS_MAX_BYTES, 1 * MB)


# ---- I-9: claimed effect ---------------------------------------------------------------------------

class ClaimedEffect(unittest.TestCase):
    def apply(self, acts, sh):
        with mock.patch.object(h, "_sh", sh):
            h.apply(acts, lambda a: None)

    def test_failed_restart_becomes_an_alert(self):
        acts = [{"kind": "restart", "node": "uny-rpc", "why": "x"}]
        self.apply(acts, Shell(rc={"restart": 3}))
        self.assertEqual(acts[0]["rc"], 3)
        self.assertEqual([a["code"] for a in acts if a["kind"] == "alert"], ["restart_failed"])

    def test_timed_out_restart_is_not_reported_as_done(self):
        acts = [{"kind": "restart", "node": "uny-rpc", "why": "x"}]
        self.apply(acts, Shell(raises={"restart": subprocess.TimeoutExpired("systemctl", 180)}))
        self.assertNotEqual(acts[0]["rc"], 0)
        self.assertIn("restart_failed", codes(acts))

    def test_successful_restart_carries_rc_zero_and_no_alert(self):
        acts = [{"kind": "restart", "node": "uny-rpc", "why": "x"}]
        self.apply(acts, Shell())
        self.assertEqual(acts[0]["rc"], 0)
        self.assertEqual(codes(acts), [])

    def test_failed_vacuum_becomes_an_alert(self):
        acts = [{"kind": "vacuum_journal", "why": "x"}]
        self.apply(acts, Shell(rc={"journalctl": 1}))
        self.assertIn("vacuum_journal_failed", codes(acts))

    def test_a_failure_text_with_a_path_never_reaches_the_heartbeat(self):
        acts = [{"kind": "restart", "node": "uny-rpc", "why": "x"}]
        self.apply(acts, Shell(raises={"restart": OSError(errno.EACCES, "denied", "/var/lib/unykorn-uny/x")}))
        self.assertNotIn("/var/lib", json.dumps(h.heartbeat(snap(), {}, acts)))

    def test_node_down_alert_names_the_node_and_not_a_looping_one(self):
        s = snap({"uny-validator@1": node(active=False), "uny-validator@2": node(active=False, restarts=50)})
        acts = h.decide(s, state(restarts_seen={"uny-validator@2": 10}))
        self.assertIn("node_down", codes(acts))
        self.assertIn("crash_loop", codes(acts))
        why = [a["why"] for a in acts if a.get("code") == "node_down"][0]
        self.assertIn("uny-validator@1", why)
        self.assertNotIn("uny-validator@2", why)


# ---- I-10, I-12: the file -------------------------------------------------------------------------

class VersionFile(TreeCase):
    def test_writer_refuses_any_version_other_than_the_known_one(self):
        path = os.path.join(self._tmp.name, "db_version")
        open(path, "w").close()
        with self.assertRaises(ValueError):
            h.write_version_file(path, "3", stamp="x", chown=False)
        self.assertEqual(os.path.getsize(path), 0)

    def test_expected_version_is_pinned(self):
        self.assertEqual(h.EXPECTED_DB_VERSION, "4")

    def test_a_symlinked_version_file_is_not_read_as_the_reference(self):
        target = os.path.join(self._tmp.name, "elsewhere")
        with open(target, "w") as f:
            f.write("4")
        vp = h.version_path("uny-validator@1")
        os.replace(vp, vp + ".real")
        os.symlink(target, vp)
        s = self.snapshot(Shell())
        self.assertEqual(s["nodes"]["uny-validator@1"]["version_size"], -1)

    def test_a_symlink_planted_at_the_backup_name_is_not_written_through(self):
        target = os.path.join(self._tmp.name, "root-owned")
        with open(target, "w") as f:
            f.write("keep")
        path = os.path.join(self._tmp.name, "db_version")
        open(path, "w").close()
        os.symlink(target, path + ".bak-x")
        h.write_version_file(path, "4", stamp="x", chown=False)
        with open(target) as f:
            self.assertEqual(f.read(), "keep")
        with open(path) as f:
            self.assertEqual(f.read(), "4")

    def test_a_file_fixed_since_the_snapshot_is_reported_as_nothing_written(self):
        acts = [{"kind": "repair_version", "node": "uny-validator@1", "version": "4", "why": "db_version empty"}]
        with mock.patch.object(h, "_sh", Shell()), mock.patch.object(h, "write_version_file") as w:
            h.apply(acts, lambda a: None)
        self.assertEqual(w.call_count, 0)
        self.assertEqual(acts[0]["rc"], 0)
        self.assertIn("nothing written", acts[0]["why"])

    def test_a_directory_is_refused(self):
        path = os.path.join(self._tmp.name, "db_version_dir")
        os.mkdir(path)
        with self.assertRaises((ValueError, OSError)):
            h.write_version_file(path, "4", stamp="x", chown=False)

    def test_apply_does_not_write_through_a_symlink_and_still_starts_the_node(self):
        target = os.path.join(self._tmp.name, "elsewhere")
        open(target, "w").close()
        vp = h.version_path("uny-validator@1")
        os.replace(vp, vp + ".real")
        os.symlink(target, vp)
        sh = Shell()
        acts = [{"kind": "repair_version", "node": "uny-validator@1", "version": "4", "why": "x"}]
        with mock.patch.object(h, "_sh", sh):
            h.apply(acts, lambda a: None)
        self.assertEqual(os.path.getsize(target), 0)
        self.assertEqual(len(sh.verbs("start")), 1)


# ---- feature (a): failed units in the snapshot and the heartbeat ----------------------------------

LIST_UNITS = ("unykorn-checkpoint.service loaded failed failed UnyKorn daily checkpoint\n"
              "apt-daily.service          loaded failed failed Daily apt download\n"
              "var-lib-x.mount            loaded failed failed A mount\n")


class FailedUnits(TreeCase):
    def test_snapshot_lists_failed_units_with_service_stripped(self):
        s = self.snapshot(Shell(failed=LIST_UNITS))
        self.assertEqual(s["failed"], ["unykorn-checkpoint", "apt-daily", "var-lib-x.mount"])

    def test_snapshot_uses_the_exact_command(self):
        sh = Shell()
        self.snapshot(sh)
        self.assertIn(("systemctl", "list-units", "--state=failed", "--no-legend", "--plain"), sh.calls)

    def test_no_failed_units_is_an_empty_list(self):
        self.assertEqual(self.snapshot(Shell())["failed"], [])

    def test_list_units_timeout_does_not_lose_the_run(self):
        s = self.snapshot(Shell(raises={"list-units": subprocess.TimeoutExpired("systemctl", 30)}))
        self.assertEqual(s["failed"], [])

    def test_heartbeat_includes_failed(self):
        beat = h.heartbeat(snap(failed=["unykorn-checkpoint"]), {}, [])
        self.assertEqual(beat["failed"], ["unykorn-checkpoint"])

    def test_heartbeat_never_carries_an_address_or_a_path_inside_a_unit_name(self):
        names = ["sshd@3-10.0.0.1:22-1.2.3.4:5555", "var-lib-x.mount", "plain-unit", "uny-validator@1"]
        beat = h.heartbeat(snap(failed=names), {}, [])
        self.assertEqual(beat["failed"], ["other", "other", "plain-unit", "uny-validator@1"])

    def test_heartbeat_carries_rc_on_actions(self):
        beat = h.heartbeat(snap(), {}, [{"kind": "restart", "node": "uny-rpc", "why": "x", "rc": 0}])
        self.assertEqual(beat["actions"][0]["rc"], 0)


# ---- feature (b): the daily checkpoint ------------------------------------------------------------

class CheckpointJob(unittest.TestCase):
    ACTION = {"kind": "restart_failed_job", "node": "unykorn-checkpoint", "why": "daily checkpoint failed"}

    def test_failed_checkpoint_gets_exactly_this_action(self):
        self.assertEqual(h.decide(snap(failed=["unykorn-checkpoint"]), state()), [self.ACTION])

    def test_no_action_when_it_is_not_failed(self):
        self.assertEqual(h.decide(snap(failed=[]), state()), [])

    def test_at_most_once_per_six_hours(self):
        st = state()
        runs = []
        for i in range(12 * 24):  # one day at the 5-min cadence
            s = snap(failed=["unykorn-checkpoint"], finalized=998 + i, best=1000 + i, at=NOW + i * 300)
            acts = h.decide(s, st)
            runs += [i for a in acts if a["kind"] == "restart_failed_job"]
            st = h.next_state(s, st, acts)
        # 1.2.0 (review2 I-4): one retry per failure episode, not one per 6 h; was [0, 72, 144, 216].
        self.assertEqual(runs, [0])

    def test_runs_exactly_this_command(self):
        sh = Shell()
        acts = [dict(self.ACTION)]
        with mock.patch.object(h, "_sh", sh):
            h.apply(acts, lambda a: None)
        # 1.2.0 (review2 I-3b): --no-block, the healer never waits on the mainnet send.
        self.assertEqual(sh.calls, [("systemctl", "start", "--no-block", "unykorn-checkpoint.service")])
        self.assertEqual(acts[0]["rc"], 0)
        self.assertEqual(codes(acts), [])

    def test_a_failed_attempt_becomes_an_alert(self):
        acts = [dict(self.ACTION)]
        with mock.patch.object(h, "_sh", Shell(rc={"start": 1})):
            h.apply(acts, lambda a: None)
        self.assertEqual(acts[0]["rc"], 1)
        self.assertEqual(codes(acts), ["restart_failed_job_failed"])

    def test_a_timed_out_attempt_becomes_an_alert(self):
        acts = [dict(self.ACTION)]
        with mock.patch.object(h, "_sh", Shell(raises={"start": subprocess.TimeoutExpired("systemctl", 240)})):
            h.apply(acts, lambda a: None)
        self.assertEqual(codes(acts), ["restart_failed_job_failed"])

    def test_no_other_failed_unit_gets_this_treatment(self):
        s = snap(failed=["apt-daily", "uny-validator@1", "uny-rpc", "unykorn-checkpoint.timer", "unykorn-checkpoint2"])
        self.assertEqual(h.decide(s, state()), [])

    def test_a_failed_attempt_is_not_retried_inside_the_window_end_to_end(self):
        s = snap(failed=["unykorn-checkpoint"])
        acts = h.decide(s, state())
        with mock.patch.object(h, "_sh", Shell(rc={"start": 1})):
            h.apply(acts, lambda a: None)
        st = h.next_state(s, state(), acts)
        self.assertEqual(st["checkpoint_attempt_at"], NOW)
        later = snap(failed=["unykorn-checkpoint"], at=NOW + 300, finalized=999, best=1001)
        self.assertNotIn("restart_failed_job", kinds(h.decide(later, st)))

    def test_a_checkpoint_attempt_does_not_spend_the_node_restart_cap(self):
        s = snap(failed=["unykorn-checkpoint"])
        st = h.next_state(s, state(), h.decide(s, state()))
        self.assertEqual(st["restarts_last_hour"], [])
        self.assertEqual(st["last_restart_at"], 0)


# ---- feature (c): units this healer must never touch ----------------------------------------------

class NeverTouch(MainCase):
    def assert_clean(self, acts):
        for a in acts:
            for forbidden in FORBIDDEN_UNITS:
                self.assertNotIn(forbidden, json.dumps(a), a)

    def test_no_decision_names_them_when_they_are_failed(self):
        for free in (20 * GB, int(2.5 * GB), 800 * MB, 100 * MB):
            with self.subTest(free=free):
                self.assert_clean(h.decide(snap(failed=list(FORBIDDEN_UNITS), free=free), state()))

    def test_no_decision_names_them_when_they_appear_as_nodes(self):
        # Even a snapshot that wrongly lists them, huge WAL, empty version file, cannot produce an action.
        extra = {u: node(active=True, version_size=0, wal=50 * GB, restarts=99) for u in FORBIDDEN_UNITS}
        extra.update({"unykorn-chain@2": node(active=False, version_size=1, wal=50 * GB)})
        for free in (20 * GB, int(2.5 * GB), 800 * MB, 100 * MB):
            with self.subTest(free=free):
                acts = h.decide(snap(extra, free=free), state(restarts_seen={u: 0 for u in FORBIDDEN_UNITS}))
                self.assert_clean(acts)
                s1 = h.next_state(snap(extra, free=free), state(), acts)
                self.assert_clean([s1])

    def test_apply_refuses_them_for_every_action_kind(self):
        for unit in FORBIDDEN_UNITS + ("uny-other", "ssh"):
            for kind in ("restart", "repair_version", "restart_failed_job"):
                with self.subTest(unit=unit, kind=kind):
                    sh = Shell()
                    acts = [{"kind": kind, "node": unit, "version": "4", "why": "x"}]
                    with mock.patch.object(h, "_sh", sh), mock.patch.object(h, "write_version_file") as w:
                        h.apply(acts, lambda a: None)
                    self.assertEqual(sh.calls, [])
                    self.assertEqual(w.call_count, 0)
                    self.assertNotEqual(acts[0].get("rc"), 0)
                    self.assertIn(f"{kind}_failed", codes(acts))

    def test_checkpoint_job_name_cannot_be_used_on_the_restart_path(self):
        sh = Shell()
        with mock.patch.object(h, "_sh", sh):
            h.apply([{"kind": "restart", "node": "unykorn-checkpoint", "why": "x"}], lambda a: None)
        self.assertEqual(sh.calls, [])

    def test_a_validator_cannot_be_started_through_the_job_path(self):
        sh = Shell()
        with mock.patch.object(h, "_sh", sh):
            h.apply([{"kind": "restart_failed_job", "node": "uny-validator@1", "why": "x"}], lambda a: None)
        self.assertEqual(sh.calls, [])


# ---- review2 fixes (1.2.0) -------------------------------------------------------------------------

class Review2Peers(unittest.TestCase):
    """I-1: >= 8 is healthy, fewer is not, unknown is not."""

    def test_more_than_eight_everywhere_allows_the_flush(self):
        s = snap({k: node(wal=2 * GB if k == "uny-validator@2" else 100 * MB, rpc_peers=10) for k in h.NODES},
                 peers=12)
        self.assertEqual(restarted(h.decide(s, state())), ["uny-validator@2"])

    def test_seven_on_one_node_still_blocks(self):
        s = snap({k: node(wal=2 * GB if k == "uny-validator@2" else 100 * MB,
                          rpc_peers=7 if k == "uny-validator@3" else 9) for k in h.NODES}, peers=9)
        self.assertEqual(restarted(h.decide(s, state())), [])

    def test_unknown_peers_still_block(self):
        s = snap({k: node(wal=2 * GB if k == "uny-validator@2" else 100 * MB,
                          rpc_peers=None if k == "uny-rpc" else 8) for k in h.NODES})
        self.assertEqual(restarted(h.decide(s, state())), [])


class Review2ReportUrl(MainCase):
    """I-2: https only, no redirect, token never in output."""

    def test_http_url_is_refused_and_says_so_without_the_token(self):
        env = {"HEAL_REPORT_URL": "HTTP://report.invalid/x", "HEAL_REPORT_TOKEN": "fake-marker-value"}
        with mock.patch.dict(os.environ, env), mock.patch.object(h.urllib.request, "urlopen") as up:
            h._report(snap(), {}, [])
        self.assertFalse(up.called)
        out = repr(self.printed)
        self.assertIn("not https", out)
        self.assertNotIn("fake-marker-value", out)
        self.assertNotIn("report.invalid", out)

    def test_https_url_is_posted_with_a_short_timeout(self):
        env = {"HEAL_REPORT_URL": "https://report.invalid/x", "HEAL_REPORT_TOKEN": "t"}
        with mock.patch.dict(os.environ, env), mock.patch.object(h.urllib.request, "urlopen") as up:
            h._report(snap(), {}, [])
        self.assertEqual(up.call_count, 1)
        self.assertLessEqual(up.call_args.kwargs["timeout"], 10)

    def test_a_redirect_is_refused_and_the_token_is_not_resent(self):
        handler = h._NoRedirect()
        req = h.urllib.request.Request("https://report.invalid/x", b"{}",
                                       {"authorization": "Bearer fake-marker-value"})
        for code in (301, 302, 303, 307, 308):
            with self.subTest(code=code), self.assertRaises(h.RedirectRefused) as cm:
                handler.redirect_request(req, None, code, "moved", {}, "http://elsewhere.invalid/")
            self.assertNotIn("fake-marker-value", str(cm.exception))
            self.assertNotIn("elsewhere", str(cm.exception))

    def test_the_opener_uses_the_no_redirect_handler_and_no_env_proxy(self):
        opener = h._report_opener()
        names = [type(x).__name__ for x in opener.handlers]
        self.assertIn("_NoRedirect", names)
        self.assertNotIn("HTTPRedirectHandler", names)
        # An empty ProxyHandler replaces the default env-reading one and registers no proxy at all.
        with mock.patch.dict(os.environ, {"https_proxy": "http://proxy.invalid:1",
                                          "HTTPS_PROXY": "http://proxy.invalid:1"}):
            handlers = h._report_opener().handlers
        self.assertFalse([x for x in handlers if isinstance(x, h.urllib.request.ProxyHandler) and x.proxies])

    def test_a_refused_redirect_is_reported_by_class_name_only(self):
        env = {"HEAL_REPORT_URL": "https://report.invalid/x", "HEAL_REPORT_TOKEN": "fake-marker-value"}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(h.urllib.request, "urlopen", side_effect=h.RedirectRefused()):
            h._report(snap(), {}, [])
        out = repr(self.printed)
        self.assertIn("heartbeat failed: RedirectRefused", out)
        self.assertNotIn("fake-marker-value", out)


class Review2Budget(unittest.TestCase):
    """I-3: per-call timeouts, a run deadline, and SIGTERM between stop and start."""

    def test_checkpoint_start_timeout_is_short(self):
        seen = []

        def sh(*args, timeout=30):
            seen.append(timeout)
            return done()

        with mock.patch.object(h, "_sh", sh):
            h.apply([{"kind": "restart_failed_job", "node": "unykorn-checkpoint", "why": "x"}], lambda a: None)
        self.assertLessEqual(seen[0], 30)

    def test_queued_checkpoint_is_not_claimed_as_done(self):
        acts = [{"kind": "restart_failed_job", "node": "unykorn-checkpoint", "why": "daily checkpoint failed"}]
        with mock.patch.object(h, "_sh", Shell()):
            h.apply(acts, lambda a: None)
        self.assertIn("not confirmed", acts[0]["why"])

    def test_past_the_deadline_no_action_runs_and_an_alert_says_so(self):
        sh = Shell()
        acts = [{"kind": "vacuum_journal", "why": "x"}, {"kind": "restart", "node": "uny-rpc", "why": "x"},
                {"kind": "repair_version", "node": "uny-validator@1", "version": "4", "why": "x"}]
        with mock.patch.object(h, "_sh", sh), mock.patch.object(h.time, "monotonic", return_value=1000.0):
            h.apply(acts, lambda a: None, deadline=999.0)
        self.assertEqual(sh.calls, [])
        self.assertEqual(codes(acts), ["run_deadline"])
        self.assertIn("3 action", [a for a in acts if a.get("code") == "run_deadline"][0]["why"])

    def test_deadline_reached_mid_run_skips_only_the_rest(self):
        sh = Shell()
        clock = iter([0.0, 500.0])
        acts = [{"kind": "restart", "node": "uny-rpc", "why": "x"}, {"kind": "vacuum_journal", "why": "x"}]
        with mock.patch.object(h, "_sh", sh), mock.patch.object(h.time, "monotonic", lambda: next(clock)):
            h.apply(acts, lambda a: None, deadline=400.0)
        self.assertEqual(sh.calls, [("systemctl", "restart", "uny-rpc")])
        self.assertIn("run_deadline", codes(acts))

    def test_main_passes_a_deadline_of_about_400_s(self):
        self.assertLessEqual(h.RUN_DEADLINE_S, 420)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(h, "STATE_DIR", d), \
                mock.patch.object(h, "read_snapshot", return_value=snap()), \
                mock.patch.object(h, "apply") as ap, mock.patch("sys.argv", ["uny_heal.py"]), \
                mock.patch("builtins.print"), mock.patch.object(h.time, "monotonic", return_value=50.0):
            h.main()
        self.assertEqual(ap.call_args.kwargs["deadline"], 50.0 + h.RUN_DEADLINE_S)

    def test_sigterm_between_stop_and_start_starts_the_node(self):
        sh = Shell()
        real = sh.__call__

        def on_call(*args, timeout=30):
            out = real(*args, timeout=timeout)
            if args[:2] == ("systemctl", "stop"):
                h._on_sigterm(15, None)  # systemd's SIGTERM lands right after the stop returned
            return out

        acts = [{"kind": "repair_version", "node": "uny-validator@2", "version": "4", "why": "x"}]
        with mock.patch.object(h, "_sh", on_call), mock.patch.object(h, "write_version_file") as w, \
                self.assertRaises(SystemExit):
            h.apply(acts, lambda a: None)
        self.assertEqual(w.call_count, 0)
        starts = [c for c in sh.calls if c[:2] == ("systemctl", "start")]
        self.assertEqual(starts, [("systemctl", "start", "uny-validator@2")], "started once, by the handler")
        self.assertEqual(h._pending_start, set())

    def test_sigterm_with_nothing_stopped_starts_nothing(self):
        sh = Shell()
        with mock.patch.object(h, "_sh", sh), self.assertRaises(SystemExit):
            h._on_sigterm(15, None)
        self.assertEqual(sh.calls, [])

    def test_a_normal_repair_leaves_nothing_pending(self):
        acts = [{"kind": "repair_version", "node": "uny-validator@1", "version": "4", "why": "x"}]
        with mock.patch.object(h, "_sh", Shell()), mock.patch.object(h, "_is_empty_regular", return_value=False):
            h.apply(acts, lambda a: None)
        self.assertEqual(h._pending_start, set())

    def test_main_installs_the_handler_and_restores_the_old_one(self):
        before = h.signal.getsignal(h.signal.SIGTERM)
        seen = {}

        def peek(*a, **k):
            seen["handler"] = h.signal.getsignal(h.signal.SIGTERM)

        with tempfile.TemporaryDirectory() as d, mock.patch.object(h, "STATE_DIR", d), \
                mock.patch.object(h, "read_snapshot", return_value=snap()), \
                mock.patch.object(h, "apply", side_effect=peek), mock.patch("sys.argv", ["uny_heal.py"]), \
                mock.patch("builtins.print"):
            h.main()
        self.assertIs(seen["handler"], h._on_sigterm)
        self.assertIs(h.signal.getsignal(h.signal.SIGTERM), before)

    def test_sigterm_during_main_still_sends_the_heartbeat(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(h, "STATE_DIR", d), \
                mock.patch.object(h, "read_snapshot", return_value=snap()), \
                mock.patch.object(h, "apply", side_effect=SystemExit(143)), mock.patch("sys.argv", ["uny_heal.py"]), \
                mock.patch.object(h, "_report") as rep, self.assertRaises(SystemExit):
            h.main()
        self.assertIn("healer_terminated", codes(rep.call_args[0][2]))


class Review2Checkpoint(unittest.TestCase):
    """I-4: one retry per failure episode, an alert while it stays failed, 6 h minimum across episodes."""

    def run_seq(self, failed_seq, st=None, step=h.CHECKPOINT_RETRY_S):
        st = st or state()
        out = []
        for i, failed in enumerate(failed_seq):
            s = snap(at=NOW + i * step, finalized=998 + i, best=1000 + i, failed=failed)
            acts = h.decide(s, st)
            out.append(acts)
            st = h.next_state(s, st, acts)
        return out, st

    def test_retried_flag_set_and_alert_while_still_failed(self):
        out, st = self.run_seq([["unykorn-checkpoint"], ["unykorn-checkpoint"]])
        self.assertIn("restart_failed_job", kinds(out[0]))
        self.assertNotIn("restart_failed_job", kinds(out[1]))
        self.assertIn("checkpoint_failed", codes(out[1]))
        self.assertTrue(st["checkpoint_retried"])

    def test_checkpoint_failed_alert_is_deduplicated_hourly(self):
        out, _ = self.run_seq([["unykorn-checkpoint"]] * 14, step=300)
        fired = [i for i, acts in enumerate(out) if "checkpoint_failed" in codes(acts)]
        self.assertEqual(fired, [1, 13])

    def test_a_new_failure_after_recovery_is_retried_once_more(self):
        out, st = self.run_seq([["unykorn-checkpoint"], [], ["unykorn-checkpoint"], ["unykorn-checkpoint"]])
        self.assertEqual([("restart_failed_job" in kinds(a)) for a in out], [True, False, True, False])

    def test_recovery_inside_six_hours_still_waits_for_the_minimum(self):
        out, _ = self.run_seq([["unykorn-checkpoint"], [], ["unykorn-checkpoint"]], step=3600)
        self.assertNotIn("restart_failed_job", kinds(out[2]))
        self.assertIn("checkpoint_failed", codes(out[2]))

    def test_unreadable_failed_list_does_not_end_the_episode(self):
        s = snap(failed=[], failed_ok=False)
        st = h.next_state(s, state(checkpoint_retried=True), [])
        self.assertTrue(st["checkpoint_retried"])

    def test_first_run_with_the_unit_failed_assumes_it_was_retried(self):
        st = h._first_run({}, snap(failed=["unykorn-checkpoint"]))
        self.assertTrue(st["checkpoint_retried"])
        self.assertNotIn("restart_failed_job", kinds(h.decide(snap(failed=["unykorn-checkpoint"]), st)))

    def test_flag_survives_a_reload_and_garbage_is_rejected(self):
        _, st = self.run_seq([["unykorn-checkpoint"]])
        self.assertTrue(h._valid_state(json.loads(json.dumps(st))))
        self.assertFalse(h._valid_state({"checkpoint_retried": "yes"}))

    def test_docstring_says_the_retry_signs_a_base_transaction(self):
        doc = h.__doc__.lower()
        for phrase in ("once per failure", "base", "signs", "holds no key"):
            self.assertIn(phrase, doc)


if __name__ == "__main__":
    unittest.main()

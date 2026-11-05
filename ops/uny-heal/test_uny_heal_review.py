#!/usr/bin/env python3
"""FORGE Phase 4 review tests for uny_heal.py. Written by the reviewer; proves findings by failing.

Naming: test_C<n>_* Critical, test_I<n>_* Important, test_M<n>_* Minor. Every one of these FAILS against
the code as reviewed and goes green only when the finding is fixed. test_held_* are attacks that did not
break the code and pass today; keep them as regression guards.

All I/O is mocked or in a temp dir. Nothing touches a real unit, a real node, or the network.
"""
import ast
import errno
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


def node(active=True, version_size=1, wal=100 * MB, restarts=0):
    return {"active": active, "version_size": version_size, "wal": wal, "restarts": restarts}


def snap(nodes=None, free=20 * GB, peers=8, best=1000, finalized=998, reference="4", at=NOW):
    base = {k: node() for k in h.NODES}
    base.update(nodes or {})
    return {"at": at, "nodes": base, "free": free, "peers": peers, "best": best,
            "finalized": finalized, "reference_version": reference}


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


class ShellRecorder:
    """Stands in for h._sh. Records every command; `show` is the literal stdout of systemctl show."""

    def __init__(self, show="0\nactive\n", rc=None, raises=None):
        self.calls, self.show, self.rc, self.raises = [], show, rc or {}, raises or {}

    def __call__(self, *args, timeout=30):
        self.calls.append(args)
        verb = args[1] if args[0] == "systemctl" else args[0]
        if verb in self.raises:
            raise self.raises[verb]
        if verb == "show":
            out = self.show[args[2]] if isinstance(self.show, dict) else self.show
            return done(stdout=out)
        return done(rc=self.rc.get(verb, 0))

    def verbs(self, verb):
        return [c for c in self.calls if c[0] == "systemctl" and c[1] == verb]


def fake_rpc(method, params=None):
    return {"system_health": {"peers": 8}, "chain_getHeader": {"number": "0x64"},
            "chain_getFinalizedHead": "0xabc"}[method]


class TreeCase(unittest.TestCase):
    """A real directory tree shaped like the node dirs, with h.ROOT pointed at it."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name.replace("\\", "/")
        p = mock.patch.object(h, "ROOT", self.root)
        p.start()
        self.addCleanup(p.stop)

    def tree(self, versions=None, wal=None):
        versions = versions or {}
        for n in h.NODES:
            os.makedirs(h.wal_dir(n), exist_ok=True)
            content = versions.get(n, b"4")
            if content is not None:
                with open(h.version_path(n), "wb") as f:
                    f.write(content)
            for i in range((wal or {}).get(n, 0)):
                with open(f"{h.wal_dir(n)}/{i:06}.log", "wb") as f:
                    f.write(b"x" * 1024)

    def snapshot(self, sh, rpc=fake_rpc):
        with mock.patch.object(h, "_sh", sh), mock.patch.object(h, "_rpc", rpc):
            return h.read_snapshot()


class MainCase(unittest.TestCase):
    """Runs h.main() end to end with a temp state dir and scripted snapshots."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.state_dir = os.path.join(self._tmp.name, "st")
        os.makedirs(self.state_dir)
        self.state_file = os.path.join(self.state_dir, "state.json")
        env = {k: v for k, v in os.environ.items() if not k.startswith("HEAL_")}
        for p in (mock.patch.object(h, "STATE_DIR", self.state_dir), mock.patch.dict(os.environ, env, clear=True),
                  mock.patch("sys.argv", ["uny_heal.py"]), mock.patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)

    def run_main(self, s, sh=None):
        sh = sh or ShellRecorder()
        with mock.patch.object(h, "read_snapshot", return_value=s), mock.patch.object(h, "_sh", sh):
            return h.main(), sh


# ---- C-1: real systemctl output order --------------------------------------------------------

SYSTEMD_255_ACTIVE = "0\nactive\n"          # literal stdout: Ubuntu 24.04, systemd 255.4, see review report
SYSTEMD_255_CRASHLOOP = "7\nactivating\n"
SYSTEMD_259_ACTIVE = "active\n0\n"          # literal stdout: systemd 259.5


class C1_SystemctlOutputOrder(TreeCase):
    """`--value` output order is the property order on the bus, not the -p order, and varies by systemd."""

    def test_C1_running_node_reads_as_active_on_ubuntu_2404(self):
        self.tree()
        s = self.snapshot(ShellRecorder(show=SYSTEMD_255_ACTIVE))
        self.assertTrue(s["nodes"]["uny-validator@1"]["active"], "running node read as down")

    def test_C1_crash_loop_counter_is_read_on_ubuntu_2404(self):
        self.tree()
        s = self.snapshot(ShellRecorder(show=SYSTEMD_255_CRASHLOOP))
        self.assertEqual(s["nodes"]["uny-validator@1"]["restarts"], 7, "NRestarts lost, crash loop can never fire")

    def test_C1_wal_flush_can_fire_at_all_on_ubuntu_2404(self):
        self.tree(wal={"uny-validator@2": 3})
        s = self.snapshot(ShellRecorder(show=SYSTEMD_255_ACTIVE))
        s["free"] = 20 * GB
        with mock.patch.object(h, "WAL_RESTART_BYTES", 1024):
            acts = h.decide(s, {"finalized": s["finalized"], "finalized_at": s["at"], "restarts_seen": {}})
        self.assertEqual(restarted(acts), ["uny-validator@2"], "healer never flushes: every node looks inactive")

    def test_C1_emergency_flush_can_fire_at_all_on_ubuntu_2404(self):
        self.tree(wal={"uny-validator@2": 3})
        s = self.snapshot(ShellRecorder(show=SYSTEMD_255_ACTIVE))
        s["free"] = 1 * GB
        with mock.patch.object(h, "WAL_EMERGENCY_BYTES", 1024):
            acts = h.decide(s, {"finalized": s["finalized"], "finalized_at": s["at"], "restarts_seen": {}})
        self.assertEqual(restarted(acts), ["uny-validator@2"], "disk emergency says nothing safe left to flush")

    def test_C1_heartbeat_counts_nodes_up_on_ubuntu_2404(self):
        self.tree()
        s = self.snapshot(ShellRecorder(show=SYSTEMD_255_ACTIVE))
        self.assertEqual(h.heartbeat(s, {}, [])["nodes_up"], 5)


# ---- C-2: the quorum guard allows a restart that drops below 6 of 8 ---------------------------

class C2_QuorumGuard(unittest.TestCase):
    """8 authorities, 6 needed. The rpc node's peers = 4 rail + AWS seen, so peers 6 means 2 AWS gone."""

    def test_C2_no_routine_restart_when_two_aws_validators_are_down(self):
        s = snap({"uny-validator@2": node(wal=2 * GB)}, peers=6)
        self.assertEqual(restarted(h.decide(s, state())), [], "6 authorities up, restart leaves 5 of 8: finality stops")

    def test_C2_no_routine_restart_when_one_aws_validator_is_down(self):
        s = snap({"uny-validator@2": node(wal=2 * GB)}, peers=7)
        self.assertEqual(restarted(h.decide(s, state())), [], "brief section 5: none if any AWS validator is down")

    def test_C2_active_does_not_mean_rejoined(self):
        # v1 and v2 were restarted earlier; systemd says active, but they have not rejoined (peers 6).
        s = snap({"uny-validator@3": node(wal=2 * GB)}, peers=6)
        st = state(last_restart_at=NOW - 300, restarts_last_hour=[NOW - 600, NOW - 300])
        self.assertEqual(restarted(h.decide(s, st)), [], "third validator bounced while two have not rejoined")


# ---- C-3: repair leaves a validator stopped ---------------------------------------------------

class C3_RepairStrandsNode(TreeCase):
    def repair(self, sh, nodes=("uny-validator@1",)):
        acts = [{"kind": "repair_version", "node": n, "version": "4", "why": "x"} for n in nodes]
        try:
            with mock.patch.object(h, "_sh", sh), mock.patch.object(h.shutil, "chown"):
                h.apply(acts, lambda a: None)
        except Exception:
            pass

    def test_C3_node_is_started_again_when_the_write_hits_enospc(self):
        self.tree(versions={"uny-validator@1": b""})
        sh = ShellRecorder()
        with mock.patch.object(h, "write_version_file", side_effect=OSError(errno.ENOSPC, "No space left")):
            self.repair(sh)
        self.assertEqual(len(sh.verbs("stop")), 1)
        self.assertEqual(len(sh.verbs("start")), 1, "validator stopped by the healer and never started")

    def test_C3_node_is_started_again_when_the_file_was_fixed_after_the_snapshot(self):
        # The snapshot saw 0 bytes (a node mid-start: File::create, then write). By now it holds "4".
        self.tree(versions={"uny-validator@1": b"4"})
        sh = ShellRecorder()
        self.repair(sh)
        self.assertEqual(len(sh.verbs("start")), 1, "a healthy validator is stopped and left stopped")

    def test_C3_node_is_started_again_when_chown_fails(self):
        self.tree(versions={"uny-validator@1": b""})
        sh = ShellRecorder()
        acts = [{"kind": "repair_version", "node": "uny-validator@1", "version": "4", "why": "x"}]
        try:
            with mock.patch.object(h, "_sh", sh), mock.patch.object(h.shutil, "chown", side_effect=LookupError("no user")):
                h.apply(acts, lambda a: None)
        except Exception:
            pass
        self.assertEqual(len(sh.verbs("start")), 1, "validator left stopped by a chown error")

    def test_C3_one_failed_repair_does_not_abandon_the_others(self):
        self.tree(versions={"uny-validator@1": b"4", "uny-validator@2": b""})
        sh = ShellRecorder()
        self.repair(sh, nodes=("uny-validator@1", "uny-validator@2"))
        self.assertEqual(len(sh.verbs("start")), 2, "second validator never repaired because the first raised")


# ---- I-1: emergency path waives every guard, ten hours before the disk is full ----------------

def disk_model(days, baseline_per_day, f0=9.7e9):
    """Walks decide/next_state at the 5-min cadence. Rates from the brief: 67.4 MB/h per validator; rpc
    654,637,401 B in 18.7 h. Baseline (non-WAL growth) is an estimate from the brief, see report."""
    v_rate, r_rate = 67.4e6 / 3600 * 300, 654_637_401 / (18.7 * 3600) * 300
    wal = {k: 0.0 for k in h.NODES}
    free, st, fin = f0, {"finalized": 1, "finalized_at": 0, "restarts_seen": {}}, 1
    emergency, routine = 0, 0
    for i in range(int(days * 288)):
        now, fin = i * 300, fin + 50
        s = {"at": now, "free": int(free), "peers": 8, "best": fin + 2, "finalized": fin, "reference_version": "4",
             "nodes": {k: node(wal=int(wal[k])) for k in h.NODES}}
        acts = h.decide(s, st)
        for a in acts:
            if a["kind"] == "restart":
                if "emergency" in a["why"]:
                    emergency += 1
                else:
                    routine += 1
                free += wal[a["node"]]
                wal[a["node"]] = 0.0
        st = h.next_state(s, st, acts)
        for k in wal:
            d = r_rate if k == "uny-rpc" else v_rate
            wal[k] += d
            free -= d
        free -= baseline_per_day / 288
    return emergency, routine, free


class I1_EmergencyPath(unittest.TestCase):
    def test_I1_emergency_does_not_take_a_third_rail_validator_with_ten_hours_of_runway(self):
        # 3 GiB at the measured 88,385 B/s is 10.1 h. Two rail validators down, restart makes 5 of 8.
        s = snap({"uny-validator@1": node(active=False), "uny-validator@2": node(active=False),
                  "uny-validator@3": node(wal=1 * GB)}, free=int(2.9 * GB))
        self.assertEqual([n for n in restarted(h.decide(s, state())) if n in VALIDATORS], [])

    def test_I1_emergency_prefers_the_rpc_node_when_a_validator_is_already_down(self):
        s = snap({"uny-validator@1": node(active=False), "uny-validator@2": node(wal=int(1.3 * GB)),
                  "uny-rpc": node(wal=int(0.6 * GB))}, free=int(2.9 * GB))
        self.assertEqual(restarted(h.decide(s, state())), ["uny-rpc"], "rpc flush costs no authority")

    def test_I1_no_validator_restart_when_the_disk_is_actually_full(self):
        # Every node start runs File::create(db_version) then write_all (sc-client-db upgrade.rs:179-184), so
        # a restart at ENOSPC is what wrote the 2026-11-04 empty files. Flush the rpc node first.
        s = snap({"uny-validator@1": node(wal=int(1.3 * GB)), "uny-rpc": node(wal=300 * MB)}, free=1 * MB)
        self.assertEqual(restarted(h.decide(s, state())), ["uny-rpc"])

    def test_I1_quorum_waiver_does_not_become_the_daily_routine_in_week_one(self):
        emergency, _, _ = disk_model(7, baseline_per_day=0.75e9)
        self.assertEqual(emergency, 0, f"{emergency} guard-free restarts in 7 days from 9.7 GB free")


# ---- I-2: None from the rpc node --------------------------------------------------------------

class I2_RpcNone(unittest.TestCase):
    def test_I2_partial_rpc_failure_is_not_healthy(self):
        # system_health answered, then chain_getHeader timed out: peers set, best and finalized None.
        s = snap({"uny-validator@2": node(wal=2 * GB)}, peers=8, best=None, finalized=None)
        self.assertEqual(restarted(h.decide(s, state())), [], "finality unknown read as lag 0, restart allowed")

    def test_I2_rpc_flapping_does_not_hide_a_frozen_chain(self):
        st, seen = state(finalized=998, finalized_at=NOW), []
        for i in range(24):  # two hours; finality frozen at 998, rpc read fails every other run
            s = snap(finalized=None if i % 2 else 998, best=None if i % 2 else 1000, at=NOW + i * 300)
            acts = h.decide(s, st)
            seen += codes(acts)
            st = h.next_state(s, st, acts)
        self.assertIn("finality_stalled", seen, "every None resets the stall clock, the alert never fires")

    def test_I2_rpc_down_is_not_reported_as_a_finality_stall(self):
        s = snap(peers=None, best=None, finalized=None)
        acts = h.decide(s, state(finalized=None, finalized_at=NOW - 700))
        self.assertNotIn("finality_stalled", codes(acts), "we do not know that; the read failed")

    def test_I2_rpc_down_is_not_reported_as_healthy(self):
        s = snap(peers=None, best=None, finalized=None)
        self.assertNotEqual(h.decide(s, state()), [], "decide's contract: empty means healthy")


# ---- I-3: routine guard does not require finality to be advancing -----------------------------

class I3_FinalityGuard(unittest.TestCase):
    def test_I3_no_routine_restart_when_finality_has_not_moved_since_last_run(self):
        s = snap({"uny-validator@2": node(wal=2 * GB)}, best=1000, finalized=998)
        st = state(finalized=998, finalized_at=NOW - 500)
        self.assertEqual(restarted(h.decide(s, st)), [], "ADR-0007 C: only after finality advancing")

    def test_I3_lag_of_25_blocks_is_not_healthy(self):
        # Brief section 7 stop line: best - finalized > 4. Normal is 2. 30 blocks is 3 minutes at 6 s.
        s = snap({"uny-validator@2": node(wal=2 * GB)}, best=1000, finalized=975)
        self.assertEqual(restarted(h.decide(s, state(finalized=974))), [])


# ---- I-4: storms the cap does not see ---------------------------------------------------------

class I4_Storms(unittest.TestCase):
    def test_I4_same_node_is_not_bounced_for_a_day_when_its_wal_does_not_shrink(self):
        st, count = state(finalized=None, finalized_at=NOW), 0
        for i in range(288):
            s = snap({"uny-validator@2": node(wal=2 * GB)}, finalized=998 + i, best=1000 + i, at=NOW + i * 300)
            acts = h.decide(s, st)
            count += len(restarted(acts))
            st = h.next_state(s, st, acts)
        self.assertLessEqual(count, 3, f"{count} restarts of one validator in 24 h, no alert")

    def test_I4_blocked_flush_raises_an_alert(self):
        cap = [NOW - 3000 + i for i in range(h.MAX_RESTARTS_PER_HOUR)]
        s = snap({"uny-validator@2": node(wal=2 * GB)})
        self.assertNotEqual(h.decide(s, state(restarts_last_hour=cap)), [], "cap hit is silent")

    def test_I4_repair_counts_against_the_cooldown_and_the_cap(self):
        s = snap({"uny-validator@1": node(active=False, version_size=0)})
        acts = h.decide(s, state())
        s1 = h.next_state(s, state(), acts)
        self.assertEqual(s1.get("last_restart_at"), NOW, "repair is a stop and start the guards never see")
        self.assertEqual(len(s1["restarts_last_hour"]), 1)

    def test_I4_repair_that_does_not_stick_is_bounded(self):
        # Node start truncates db_version again (disk still too full for it): empty on every run.
        st, repairs = state(), 0
        for i in range(36):  # three hours
            s = snap({"uny-validator@1": node(active=False, version_size=0)}, at=NOW + i * 300)
            acts = h.decide(s, st)
            repairs += kinds(acts).count("repair_version")
            st = h.next_state(s, st, acts)
        self.assertLessEqual(repairs, h.MAX_RESTARTS_PER_HOUR, f"{repairs} stop/start cycles in 3 h, no alert")

    def test_I4_active_validators_are_not_all_bounced_in_one_run(self):
        s = snap({f"uny-validator@{i}": node(active=True, version_size=0) for i in (1, 2, 3, 4)})
        self.assertLessEqual(kinds(h.decide(s, state())).count("repair_version"), 1,
                             "four running validators stopped in one run: 4 of 8 left")


# ---- I-5: actions that are not recorded -------------------------------------------------------

class I5_ActionsNotRecorded(MainCase):
    def big(self, at):
        return snap({"uny-validator@2": node(wal=2 * GB)}, at=at)

    def test_I5_restart_is_recorded_when_systemctl_times_out(self):
        sh = ShellRecorder(raises={"restart": subprocess.TimeoutExpired("systemctl", 180)})
        try:
            self.run_main(self.big(NOW), sh)
        except Exception:
            pass
        self.assertEqual(len(sh.verbs("restart")), 1)
        self.assertTrue(os.path.exists(self.state_file), "restart was attempted but no guard state was written")
        with open(self.state_file) as f:
            self.assertEqual(json.load(f).get("last_restart_at"), NOW)

    def test_I5_unwritable_state_does_not_unbound_restarts(self):
        sh = ShellRecorder()
        with mock.patch.object(h.json, "dump", side_effect=OSError(errno.ENOSPC, "No space left")):
            for i in range(12):  # one hour at the 5-min cadence
                try:
                    self.run_main(self.big(NOW + i * 300), sh)
                except OSError:
                    pass
        self.assertLessEqual(len(sh.verbs("restart")), h.MAX_RESTARTS_PER_HOUR,
                             "state write fails on a full disk, so the hourly cap never counts")

    def test_I5_heartbeat_goes_out_when_an_action_raises(self):
        sh = ShellRecorder(raises={"restart": subprocess.TimeoutExpired("systemctl", 180)})
        with mock.patch.dict(os.environ, {"HEAL_REPORT_URL": "https://report.invalid/x", "HEAL_REPORT_TOKEN": "t"}), \
                mock.patch.object(h.urllib.request, "urlopen") as post:
            try:
                self.run_main(self.big(NOW), sh)
            except Exception:
                pass
        self.assertEqual(post.call_count, 1, "the run that failed is the one nobody hears about")


class I5_EventLog(unittest.TestCase):
    def test_I5_event_log_enospc_does_not_abort_the_emergency_restart(self):
        sh = ShellRecorder()
        acts = [{"kind": "vacuum_journal", "why": "x"}, {"kind": "restart", "node": "uny-rpc", "why": "x"}]

        def log(_):
            raise OSError(errno.ENOSPC, "No space left")

        try:
            with mock.patch.object(h, "_sh", sh):
                h.apply(acts, log)
        except OSError:
            pass
        self.assertEqual(len(sh.verbs("restart")), 1, "a full disk stops the event log, which stops the flush")


# ---- I-6: state.json ---------------------------------------------------------------------------

class I6_StateFile(MainCase):
    def assert_survives(self, content):
        with open(self.state_file, "w") as f:
            f.write(content)
        try:
            rc, _ = self.run_main(snap())
        except Exception as e:
            self.fail(f"healer dies on its own state file and stays dead until a human acts: {e!r}")
        self.assertEqual(rc, 0)

    def test_I6_zero_byte_state_file_does_not_kill_the_healer(self):
        self.assert_survives("")

    def test_I6_truncated_state_file_does_not_kill_the_healer(self):
        self.assert_survives('{"finalized": 99')

    def test_I6_state_of_the_wrong_type_does_not_kill_the_healer(self):
        self.assert_survives("[]")

    def test_I6_field_of_the_wrong_type_does_not_kill_the_healer(self):
        self.assert_survives(json.dumps({"finalized": 998, "finalized_at": NOW, "restarts_last_hour": None}))


# ---- I-7: read_snapshot raises and the whole run is lost --------------------------------------

class I7_SnapshotFailures(TreeCase):
    def attempt(self, *a, **kw):
        try:
            return self.snapshot(*a, **kw)
        except Exception as e:
            self.fail(f"read_snapshot raised, so no repair, flush or heartbeat this run: {e!r}")

    def test_I7_wal_file_deleted_during_the_scan(self):
        self.tree()
        real = h.glob.glob
        with mock.patch.object(h.glob, "glob", side_effect=lambda p: real(p) + [p.replace("*", "gone")]):
            self.attempt(ShellRecorder())

    def test_I7_systemctl_timeout(self):
        self.tree()
        self.attempt(ShellRecorder(raises={"show": subprocess.TimeoutExpired("systemctl", 30)}))

    def test_I7_binary_garbage_in_a_version_file(self):
        self.tree(versions={"uny-validator@1": b"\x81\xff\x00"})
        self.attempt(ShellRecorder())

    def test_I7_garbage_in_the_first_version_file_does_not_block_the_repair(self):
        # v1 holds NUL bytes (size > 0), rpc holds a clean 4, v3 is empty. A clean reference exists.
        self.tree(versions={"uny-validator@1": b"\x00\x00", "uny-validator@3": b""})
        s = self.attempt(ShellRecorder())
        self.assertEqual(s["reference_version"], "4", "first non-empty file wins even when it is garbage")


# ---- I-8: replay of the real incident ---------------------------------------------------------

class I8_IncidentReplay(unittest.TestCase):
    def test_I8_disk_full_with_empty_versions_flushes_the_one_node_that_can_free_space(self):
        # 2026-11-04 shape: v1..4 crash looping on empty files, rpc up, disk full. Vacuum frees at most the
        # journal. The only WAL that a restart can release is the rpc node's, and it is never tried.
        s = snap({**{v: node(active=False, version_size=0, wal=int(1.2 * GB)) for v in VALIDATORS},
                  "uny-rpc": node(wal=800 * MB)}, free=100 * MB)
        self.assertEqual(restarted(h.decide(s, state())), ["uny-rpc"], "stuck: alert forever, no space ever made")

    def test_I8_no_reference_still_vacuums_when_the_disk_is_low(self):
        s = snap({k: node(active=False, version_size=0) for k in h.NODES}, free=100 * MB, reference=None)
        self.assertIn("vacuum_journal", kinds(h.decide(s, state())))


# ---- I-9: claimed effect, reported as done without checking -----------------------------------

class I9_ClaimedEffect(TreeCase):
    def test_I9_repair_does_not_write_when_the_stop_failed(self):
        self.tree(versions={"uny-validator@1": b""})
        sh = ShellRecorder(rc={"stop": 1})
        acts = [{"kind": "repair_version", "node": "uny-validator@1", "version": "4", "why": "x"}]
        with mock.patch.object(h, "_sh", sh), mock.patch.object(h, "write_version_file") as w:
            h.apply(acts, lambda a: None)
        self.assertEqual(w.call_count, 0, "stop failed, node may be running, version file written anyway")

    def test_I9_failed_start_after_repair_is_recorded(self):
        self.tree(versions={"uny-validator@1": b""})
        sh = ShellRecorder(rc={"start": 1})
        acts = [{"kind": "repair_version", "node": "uny-validator@1", "version": "4", "why": "x"}]
        with mock.patch.object(h, "_sh", sh), mock.patch.object(h.shutil, "chown"):
            h.apply(acts, lambda a: None)
        self.assertEqual(acts[0].get("rc"), 1, "repair logged as done, start failed, nothing says so")

    def test_I9_heartbeat_reports_a_failed_restart(self):
        act = {"kind": "restart", "node": "uny-validator@2", "why": "wal", "rc": 1}
        self.assertEqual(h.heartbeat(snap(), {}, [act])["actions"][0].get("rc"), 1, "failed restart reads as a restart")

    def test_I9_a_node_that_is_simply_down_is_not_reported_healthy(self):
        # Exactly what C-3 leaves behind: stopped, good version file, NRestarts not moving.
        s = snap({"uny-validator@1": node(active=False)})
        self.assertNotEqual(h.decide(s, state()), [], "validator down, decide returns empty: empty means healthy")


# ---- I-10: numeric is not enough for the reference --------------------------------------------

class I10_Reference(unittest.TestCase):
    def test_I10_reference_must_be_the_known_db_version(self):
        # sc-client-db upgrade.rs: 0 refused, 1..3 run migrations on the open db, >4 refused, only 4 is a no-op.
        # The hand repair of 2026-11-05 pinned 4 and stopped otherwise. isdigit() also accepts a superscript.
        for bad in ("0", "1", "2", "3", "5", "44", "²"):
            with self.subTest(reference=bad):
                s = snap({"uny-validator@1": node(active=False, version_size=0)}, reference=bad)
                self.assertNotIn("repair_version", kinds(h.decide(s, state())))


# ---- I-11: crash loop detection ---------------------------------------------------------------

class I11_CrashLoop(unittest.TestCase):
    def test_I11_slow_crash_loop_is_seen_across_runs(self):
        # NRestarts +2 per 5 min = one crash every 150 s. restarts_seen is overwritten every run, so it never hits 3.
        st, seen = state(restarts_seen={"uny-validator@1": 0}), []
        for i in range(24):
            s = snap({"uny-validator@1": node(active=False, restarts=2 * (i + 1))}, finalized=998 + i,
                     best=1000 + i, at=NOW + i * 300)
            acts = h.decide(s, st)
            seen += codes(acts)
            st = h.next_state(s, st, acts)
        self.assertIn("crash_loop", seen, "48 automatic restarts in two hours, no alert")

    def test_I11_a_crash_looper_caught_in_its_active_moment_blocks_the_flush(self):
        s = snap({"uny-validator@1": node(active=True, restarts=12), "uny-validator@2": node(wal=2 * GB)})
        acts = h.decide(s, state(restarts_seen={"uny-validator@1": 10}))
        self.assertEqual(restarted(acts), [], "v1 is restarting every 150 s; a second validator gets bounced")


# ---- I-12: root writing through a path the node user controls ---------------------------------

class I12_Symlink(unittest.TestCase):
    def test_I12_symlinked_db_version_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            target = os.path.join(d, "root-owned-empty-file")
            open(target, "w").close()
            link = os.path.join(d, "db_version")
            os.symlink(target, link)
            try:
                h.write_version_file(link, "4", stamp="x", chown=False)
            except Exception:
                pass
            self.assertEqual(os.path.getsize(target), 0, "root followed the link; with chown on, uny now owns the target")


# ---- Minor ------------------------------------------------------------------------------------

class Minor(MainCase):
    def test_M1_cooldown_is_longer_than_the_timer_cadence(self):
        self.assertGreater(h.RESTART_COOLDOWN_S, 300, "240 s under a 300 s timer: the guard can never block")

    def test_M2_same_alert_is_not_repeated_every_run(self):
        st, n = state(finalized=500, finalized_at=NOW - 700), 0
        for i in range(12):
            s = snap(finalized=500, best=1000, at=NOW + i * 300)
            acts = h.decide(s, st)
            n += len(codes(acts))
            st = h.next_state(s, st, acts)
        self.assertLessEqual(n, 2, f"{n} identical alerts in an hour")

    def test_M3_version_write_is_durable(self):
        path = os.path.join(self.state_dir, "db_version")
        open(path, "w").close()
        with mock.patch.object(h.os, "fsync") as sync:
            h.write_version_file(path, "4", stamp="x", chown=False)
        self.assertGreaterEqual(sync.call_count, 1, "power loss after this write brings back the 0-byte file")

    def test_M4_dry_run_writes_nothing(self):
        fresh = os.path.join(self.state_dir, "fresh")
        with mock.patch.object(h, "STATE_DIR", fresh), mock.patch("sys.argv", ["uny_heal.py", "--dry-run"]):
            self.run_main(snap())
        self.assertFalse(os.path.exists(fresh))


# ---- Attacks that did not break the code ------------------------------------------------------

class Held(TreeCase):
    def test_held_no_none_combination_raises_in_decide_or_next_state(self):
        for peers in (None, 8):
            for best in (None, 1000):
                for fin in (None, 998):
                    for free in (1 * GB, 20 * GB):
                        s = snap({"uny-validator@2": node(wal=2 * GB)}, peers=peers, best=best, finalized=fin, free=free)
                        acts = h.decide(s, state())
                        h.next_state(s, state(), acts)
                        h.heartbeat(s, state(), acts)

    def test_held_rpc_fully_down_blocks_the_routine_restart(self):
        s = snap({"uny-validator@2": node(wal=2 * GB)}, peers=None, best=None, finalized=None)
        self.assertEqual(restarted(h.decide(s, state())), [])

    def test_held_rpc_unreachable_leaves_snapshot_none_without_raising(self):
        self.tree()

        def dead(method, params=None):
            raise OSError("refused")

        s = self.snapshot(ShellRecorder(), rpc=dead)
        self.assertEqual((s["peers"], s["best"], s["finalized"]), (None, None, None))

    def test_held_missing_version_file_and_wal_dir_do_not_raise_and_are_not_repaired(self):
        self.tree(versions={"uny-validator@1": None})
        s = self.snapshot(ShellRecorder())
        self.assertEqual(s["nodes"]["uny-validator@1"]["version_size"], -1)
        self.assertNotIn("repair_version", kinds(h.decide(s, state(finalized=s["finalized"]))))
        with mock.patch.object(h, "ROOT", self.root + "/nothing-here"):
            s2 = self.snapshot(ShellRecorder())
        self.assertEqual(s2["nodes"]["uny-rpc"]["wal"], 0)
        self.assertIsNone(s2["reference_version"])

    def test_held_node_with_missing_version_is_never_picked_for_a_restart(self):
        s = snap({"uny-validator@2": node(version_size=-1, wal=9 * GB), "uny-validator@3": node(wal=2 * GB)}, peers=8)
        self.assertEqual(restarted(h.decide(s, state())), ["uny-validator@3"])

    def test_held_enospc_mid_write_leaves_the_file_empty_never_wrong(self):
        self.tree(versions={"uny-rpc": b""})
        path = h.version_path("uny-rpc")
        real_open = open

        class Full:
            def __init__(self, f): self.f = f
            def __enter__(self): return self
            def write(self, _): raise OSError(errno.ENOSPC, "No space left")
            def __exit__(self, *a): self.f.close()

        def fake(p, mode="r", *a, **kw):
            f = real_open(p, mode, *a, **kw)
            return Full(f) if p == path and mode == "w" else f

        with mock.patch("builtins.open", fake), self.assertRaises(OSError):
            h.write_version_file(path, "4", stamp="x", chown=False)
        self.assertEqual(os.path.getsize(path), 0)

    def test_held_written_version_has_no_newline_and_reference_is_stripped(self):
        # u32::from_str_radix rejects "4\n"; a reference file holding "4\n" must still write bare "4".
        self.tree(versions={"uny-rpc": b"4\n", "uny-validator@1": b"", "uny-validator@2": b"4\n",
                            "uny-validator@3": b"4\n", "uny-validator@4": b"4\n"})
        s = self.snapshot(ShellRecorder())
        self.assertEqual(s["reference_version"], "4")
        h.write_version_file(h.version_path("uny-validator@1"), s["reference_version"], stamp="x", chown=False)
        with open(h.version_path("uny-validator@1"), "rb") as f:
            self.assertEqual(f.read(), b"4")

    def test_held_counter_reset_by_the_healers_own_restart_is_not_a_crash_loop(self):
        s = snap({"uny-validator@2": node(restarts=0)})
        self.assertNotIn("crash_loop", codes(h.decide(s, state(restarts_seen={"uny-validator@2": 500}))))

    def test_held_crash_loop_in_a_never_seen_node_does_not_raise(self):
        self.assertEqual(h.decide(snap({"uny-validator@1": node(restarts=99)}), state()), [])

    def test_held_only_these_commands_ever_run(self):
        self.tree(versions={"uny-validator@1": b""})
        sh = ShellRecorder()
        acts = [{"kind": "repair_version", "node": "uny-validator@1", "version": "4", "why": "x"},
                {"kind": "restart", "node": "uny-rpc", "why": "x"}, {"kind": "vacuum_journal", "why": "x"},
                {"kind": "alert", "code": "x", "why": "x"}]
        with mock.patch.object(h, "_sh", sh), mock.patch.object(h.shutil, "chown"):
            h.apply(acts, lambda a: None)
        allowed = {("systemctl", "stop"), ("systemctl", "start"), ("systemctl", "restart"),
                   ("journalctl", "--vacuum-size=100M")}
        self.assertTrue({c[:2] for c in sh.calls} <= allowed, sh.calls)
        self.assertEqual(sh.calls[0][2], "uny-validator@1")

    def test_held_source_has_no_delete_call_and_no_key_path(self):
        src = os.path.join(os.path.dirname(os.path.abspath(h.__file__)), "uny_heal.py")
        with open(src, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        self.assertFalse(attrs & {"remove", "unlink", "rmtree", "rmdir", "truncate", "move", "rename"}, attrs)
        doc = ast.get_docstring(tree)
        strings = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                   and n.value.strip() != (doc or "").strip()]
        for s in strings:
            for banned in ("keystore", "node.key", "--state-pruning", "--db-cache", "purge-chain", "besu", "unykorn-chain@"):
                self.assertNotIn(banned, s.lower())
        for n in h.NODES:
            self.assertTrue(h.wal_dir(n).endswith("chains/unykorn_beta/db/full"))

    def test_held_zero_baseline_model_never_reaches_the_emergency_line(self):
        emergency, routine, free = disk_model(30, baseline_per_day=0.0)
        self.assertEqual(emergency, 0)
        self.assertGreater(routine, 0)
        self.assertGreater(free, 3 * GB)


class HeldHeartbeat(MainCase):
    def test_held_posted_heartbeat_carries_no_token_path_or_address(self):
        s = snap({"uny-validator@1": node(active=False, version_size=0)})
        env = {"HEAL_REPORT_URL": "https://report.invalid/x", "HEAL_REPORT_TOKEN": "fake-marker-value"}
        with mock.patch.dict(os.environ, env), mock.patch.object(h.urllib.request, "urlopen") as post, \
                mock.patch.object(h, "write_version_file"):
            self.run_main(s)
        body = post.call_args[0][0].data.decode()
        for banned in ("fake-marker-value", "/var/lib", "127.0.0.1", "9948", "100.81", "129.213", "keystore", "node.key"):
            self.assertNotIn(banned, body)
        self.assertEqual(set(json.loads(body)), {"source", "healer", "at", "nodes_up", "nodes_total", "peers", "best",
                                                 "finalized", "disk_free_gb", "wal_gb", "actions"})

    def test_held_missing_state_file_is_a_clean_first_run(self):
        rc, sh = self.run_main(snap())
        self.assertEqual(rc, 0)
        self.assertEqual(sh.calls, [])
        with open(self.state_file) as f:
            self.assertEqual(json.load(f)["finalized"], 998)


if __name__ == "__main__":
    unittest.main()

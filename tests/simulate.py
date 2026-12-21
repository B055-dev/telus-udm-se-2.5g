"""Offline only. Uses an in-memory register model and temporary state files."""

from pathlib import Path
import tempfile, sys, unittest, hashlib
from unittest.mock import patch, Mock

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "experimental"), str(root)]
import boot as b

real_cycle = b.cycle
real_renew = b.renew
p = b.p
if Path(p.__file__).with_name("profiles.json").exists():
    p.load_profiles()
else:
    # Synthetic, in-memory registers only. Never serialized or accepted by the loader.
    n = 151 - len(
        {(i, p.PROG["polarity_rx_reg"]) for i in range(4)}
        | {(row[0], row[1]) for row in p.PROG["common"]}
    )
    for name, val in (("sgmii", 1), ("sgmii25", 2)):
        p.PROG[name]["pma"] = [[4, 1000 + i, val] for i in range(n)]


class Simulation(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        d = Path(t.name)
        for name, value in dict(
            net=d,
            passed=d / "passed",
            verified=d / "verified",
            indexfile=d / "index",
            owner=d / "owner",
            wd=d,
            poll=d / "poll",
            lock=d / "lock",
            pending=d / "pending",
            mode="trial",
            notify=Mock(),
            ping=Mock(return_value=True),
            web=Mock(return_value=True),
            shutdown=Mock(return_value=False),
            renew=Mock(),
            cycle=Mock(),
        ).items():
            setattr(b, name, value)
        for name, value in zip(
            ("state", "identity", "timeout", "nowayout", "carrier", "speed", "poll"),
            ("inactive", "sp805-wdt", "17", "0", "1", "1000", "100"),
        ):
            (d / name).write_text(value)
        (d / "ifindex").write_text("3")
        g = dict(irst=0x11F0, synthready=1, ictl_pcs=0, ipd_multi_synth=1)
        lane = {(i, "ictl_multi"): 0x10110010 for i in range(4)}
        lane.update({(i, "ipd_multi"): v for i, v in enumerate([0, 0, 3, 0])})
        regs = {}

        def pw(i, a, v):
            for j in (range(4) if i == 7 else [i]):
                regs[j, a] = v

        def arm(*args):
            (d / "state").write_text("active")
            return 99

        def replace(obj, name, val):
            ctx = patch.object(obj, name, val)
            ctx.start()
            self.addCleanup(ctx.stop)

        self.receiver = Mock()
        self.receiver.r.return_value = 0x85
        replace(p, "ser", Mock(return_value=self.receiver))
        replace(
            b,
            "subprocess",
            Mock(run=Mock(side_effect=AssertionError("unexpected subprocess"))),
        )
        import itertools

        replace(b.time, "monotonic", lambda c=itertools.count(): next(c))
        replace(p, "g_r", g.__getitem__)
        replace(p, "g_w", g.__setitem__)
        replace(p, "l_r", lambda i, k: lane[i, k])
        replace(p, "l_w", lambda i, k, v: lane.__setitem__((i, k), v))
        replace(p, "pma_r", lambda i, a: regs.get((i, a), 7))
        replace(p, "pma_w", pw)
        replace(
            b,
            "os",
            Mock(
                open=Mock(side_effect=arm),
                write=Mock(return_value=1),
                close=Mock(side_effect=lambda fd: (d / "state").write_text("inactive")),
                O_WRONLY=1,
                environ={"SERVICE_RESULT": "success", "INVOCATION_ID": "simulation"},
            ),
        )
        replace(b.preflight, "route_ok", Mock(return_value=True))
        replace(p.time, "sleep", lambda _: None)
        self.saved = b.snapshot()

    def restored(self):
        self.assertEqual(b.state(), b.base)
        self.assertEqual(b.snapshot(), self.saved)
        self.assertEqual(b.poll.read_text().strip(), "100")
        self.assertFalse(b.pending.exists() or b.lock.exists())

    def test_trial(self):
        b.run()
        self.assertEqual(b.state()[-1][2], 0x10220010)
        b.notify.assert_called_once()
        self.assertFalse(b.verified.exists())
        b.recover()
        self.assertTrue(b.verified.exists())
        self.restored()

    def test_receiver_unlocked(self):
        self.receiver.r.return_value = 0
        with self.assertRaisesRegex(RuntimeError, "receiver"):
            b.run()
        b.notify.assert_not_called()
        b.recover()
        self.assertFalse(b.verified.exists())
        self.restored()

    def test_renew_before_cycle(self):
        b.run()
        b.web.return_value = b.ping.return_value = False

        def online():
            b.web.return_value = b.ping.return_value = True

        b.renew.side_effect = online
        b.recover()
        self.restored()
        b.renew.assert_called_once()
        b.cycle.assert_not_called()

    def test_recover_by_cycle(self):
        b.run()
        b.web.return_value = b.ping.return_value = False

        def online():
            b.web.return_value = b.ping.return_value = True

        b.cycle.side_effect = online
        b.recover()
        self.restored()
        b.renew.assert_called_once()
        b.cycle.assert_called_once()

    def test_outage_persists(self):
        b.run()
        b.web.return_value = b.ping.return_value = False
        with self.assertRaisesRegex(RuntimeError, "did not recover"):
            b.recover()
        self.assertTrue(b.lock.exists())
        self.assertFalse(b.verified.exists())
        self.assertEqual(b.renew.call_count, 2)
        b.cycle.assert_called_once()

    def test_shutdown(self):
        b.run()
        b.mode = "keep"
        b.shutdown.return_value = True
        b.recover()
        self.restored()
        b.cycle.assert_not_called()

    def test_consecutive_success(self):
        b.run()
        b.web.side_effect = [True, False, True, True]
        n = b.web.call_count
        b.recover()
        self.assertEqual(b.web.call_count - n, 4)
        self.restored()

    def test_no_wan(self):
        b.ping.side_effect = [True, False, True, True]
        with self.assertRaises(RuntimeError):
            b.run()
        b.recover()
        self.assertFalse(b.verified.exists())
        self.restored()

    def test_wrong_lane(self):
        p.l_w(0, "ipd_multi", 3)
        with self.assertRaises(RuntimeError):
            b.run()
        b.os.open.assert_not_called()

    def test_missing_recovery(self):
        b.run()
        b.ping.return_value = False
        with self.assertRaisesRegex(RuntimeError, "did not recover"):
            b.recover()
        self.assertTrue(b.lock.exists())
        self.assertFalse(b.verified.exists())
        self.assertEqual(b.state(), b.base)

    def test_https_down(self):
        b.run()
        b.web.return_value = False
        with self.assertRaisesRegex(RuntimeError, "did not recover"):
            b.recover()
        self.assertTrue(b.lock.exists())
        self.assertFalse(b.verified.exists())

    def test_interrupted(self):
        b.lock.touch()
        with self.assertRaises(RuntimeError):
            b.run()
        b.os.open.assert_not_called()

    def test_failure_after_ready(self):
        b.mode = "keep"
        b.web.side_effect = [True] * 3 + [False] * 5
        with patch.object(
            b.time, "monotonic", side_effect=[0, 4, 4, 8, 8, 12, 12, 16, 16, 20, 20]
        ), patch.object(b, "ping", side_effect=[True] * 5 + [False] * 5):
            with self.assertRaisesRegex(RuntimeError, "WAN_OR_CLOCK_LOST"):
                b.run()
        b.web.side_effect = None
        self.assertTrue(b.pending.exists())
        b.recover()
        self.restored()

    def test_failed_service_cannot_authorize_keep(self):
        b.run()
        b.os.environ["SERVICE_RESULT"] = "timeout"
        b.recover()
        self.assertFalse(b.verified.exists())
        self.restored()

    def test_other_invocation_cannot_restore(self):
        b.owner.write_text("trial:other")
        with patch.object(b, "recover") as restore:
            b.main("cleanup-trial")
            restore.assert_not_called()
        self.assertTrue(b.owner.exists())

    def test_incompatible_hardware(self):
        info = dict(shortname="UDMPROSE", systemid="ea2c", boardrevision="26")
        port = dict(
            identification=dict(id="eth9"),
            status=dict(speed="auto"),
            ethernet=dict(sfp=dict(part="3FE46541AA")),
        )
        b.preflight.verify_device(info, [port])
        with self.assertRaises(RuntimeError):
            b.preflight.verify_device(dict(info, boardrevision="25"), [port])
        with self.assertRaises(RuntimeError):
            b.preflight.verify_device(info, [dict(port, ethernet={})])
        with self.assertRaises(RuntimeError):
            b.preflight.verify_device(
                info, [dict(port, status=dict(speed="2500-full"))]
            )

    def test_wrong_index(self):
        b.run()
        (b.net / "ifindex").write_text("99")
        with self.assertRaisesRegex(RuntimeError, "identity"):
            b.recover()
        self.assertTrue(b.lock.exists())

    def test_partial_transition(self):
        real = p.serdes_mode_set

        def interrupt(mode):
            if mode == "sgmii25":
                p.g_w("irst", 0)
                for i in range(4):
                    p.l_w(i, "ipd_multi", 3)
                p.pma_w(2, p.PROG["polarity_rx_reg"], 31)
                raise RuntimeError("partial transition")
            real(mode)

        with patch.object(p, "serdes_mode_set", interrupt):
            with self.assertRaisesRegex(RuntimeError, "partial transition"):
                b.run()
        b.recover()
        self.restored()
        self.assertFalse(b.verified.exists())

    def test_corrupt_snapshot(self):
        b.run()
        b.pending.write_text("[[999, 999, 999]]")
        with self.assertRaisesRegex(RuntimeError, "Invalid recovery snapshot"):
            b.recover()
        self.assertTrue(b.lock.exists())
        self.assertFalse(b.verified.exists())

    def test_https_alone_does_not_drop_link(self):
        b.run()
        b.web.return_value = False
        b.notify.side_effect = [None, StopIteration]
        with patch.object(b.time, "monotonic", side_effect=[0, 65, 66]):
            with self.assertRaises(StopIteration):
                b.monitor()
        b.web.assert_called()

    def test_all_indirect_access_at_slow_poll(self):
        read, write = p.pma_r, p.pma_w

        def guard(fn):
            def checked(*args):
                self.assertEqual(b.poll.read_text().strip(), "2000")
                return fn(*args)

            return checked

        with patch.object(p, "pma_r", guard(read)), patch.object(
            p, "pma_w", guard(write)
        ):
            b.run()
            b.recover()
        self.restored()

    def test_unstable_snapshot(self):
        with patch.object(b, "snapshot", side_effect=[self.saved, []] * 3):
            with self.assertRaisesRegex(RuntimeError, "unstable"):
                b.run()
        b.os.open.assert_not_called()
        self.assertEqual(b.poll.read_text().strip(), "100")
        b.recover()
        self.restored()

    def test_restore_recheck(self):
        b.run()
        with patch.object(
            b, "snapshot", side_effect=[[], self.saved, self.saved]
        ), patch.object(p, "serdes_mode_set", wraps=p.serdes_mode_set) as switch:
            b.recover()
            switch.assert_called_once_with("sgmii")
        self.restored()

    def test_repeated_bad_restore(self):
        b.run()
        with patch.object(b, "snapshot", return_value=[]):
            with self.assertRaisesRegex(RuntimeError, "verification failed"):
                b.recover()
        self.assertTrue(b.pending.exists() and b.lock.exists())
        self.assertEqual(b.poll.read_text().strip(), "100")
        b.cycle.assert_not_called()

    def test_killed_during_snapshot(self):
        b.indexfile.write_text("3")
        b.lock.touch()
        b.poll.write_text("2000")
        b.recover()
        self.restored()

    def test_signal_during_watchdog(self):
        import signal, os

        calls = []
        previous = signal.signal(signal.SIGTERM, lambda *_: calls.append("TERM"))
        try:
            with b.transition_watchdog():
                os.kill(os.getpid(), signal.SIGTERM)
                self.assertFalse(calls)
            b.os.write.assert_called_once_with(99, b"V")
            b.os.close.assert_called_once_with(99)
            self.assertEqual(calls, ["TERM"])
        finally:
            signal.signal(signal.SIGTERM, previous)

    def test_disarm_exception_closes_fd(self):
        b.os.write.side_effect = OSError("disarm")
        with self.assertRaises(OSError):
            b.run()
        b.os.close.assert_called_once_with(99)
        b.recover()
        self.restored()

    def test_tampered_profile(self):
        bad = b.net / "bad.json"
        bad.write_bytes(b"{}")
        with self.assertRaises(ValueError):
            p.load_profiles(bad)

    def test_router_only_lifecycle(self):
        b.os.environ["NOTIFY_SOCKET"] = "simulated"
        with patch.object(b, "platform_check"), patch.object(b.preflight, "check"):
            with self.assertRaises(FileNotFoundError):
                b.main("prepare-keep")
            b.main("prepare-trial")
            b.main("trial")
            b.main("cleanup-trial")
            self.restored()
            self.assertTrue(b.verified.exists())
            b.main("prepare-keep")
            b.os.environ["SERVICE_RESULT"] = "timeout"
            b.main("cleanup-keep")
            self.assertFalse(b.verified.exists())
            self.assertFalse(b.owner.exists())

    def test_cycle_arms_up_before_down(self):
        b.subprocess.run.side_effect = [None, OSError("down failed"), None]
        with self.assertRaises(OSError):
            real_cycle()
        calls = [c.args[0] for c in b.subprocess.run.call_args_list]
        self.assertEqual(calls[0][0], "systemd-run")
        self.assertEqual(
            [c[-2:] for c in calls], [["eth9", "up"], ["eth9", "down"], ["eth9", "up"]]
        )

    def test_no_cycle_if_timer_fails(self):
        b.subprocess.run.side_effect = OSError("timer")
        with self.assertRaises(OSError):
            real_cycle()
        self.assertEqual(b.subprocess.run.call_count, 1)

    def test_renew_target(self):
        with patch.object(b, "client", side_effect=[123, 124, 123, 123]):
            real_renew()
            b.os.kill.assert_not_called()
            real_renew()
            b.os.kill.assert_called_once_with(123, b.signal.SIGUSR1)

    def test_helper(self):
        self.assertIn(
            hashlib.sha256(Path(p.__file__).read_bytes()).hexdigest(),
            Path(b.__file__).read_text(),
        )


if __name__ == "__main__":
    unittest.main()

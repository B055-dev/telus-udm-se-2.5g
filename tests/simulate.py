"""Offline only. Uses an in-memory register model and temporary state files."""

from pathlib import Path
import tempfile, sys, unittest, hashlib
from unittest.mock import patch, Mock

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "experimental"), str(root)]
import boot as b

p = b.p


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
            b.time, "monotonic", side_effect=[0, 4, 8, 12, 16, 20]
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

    def test_periodic_https(self):
        b.run()
        b.web.return_value = False
        with patch.object(b.time, "monotonic", side_effect=[0, 4, 4, 65, 65]):
            with self.assertRaisesRegex(RuntimeError, "WAN_OR_CLOCK_LOST"):
                b.monitor()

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

    def test_helper(self):
        self.assertIn(
            hashlib.sha256(Path(p.__file__).read_bytes()).hexdigest(),
            Path(b.__file__).read_text(),
        )


if __name__ == "__main__":
    unittest.main()

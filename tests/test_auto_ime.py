import ctypes
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from kana_rewriter.auto_ime import CommitState, Focus, AutoImeMonitor, tick_count, FOCUS_RETRY_MS
from kana_rewriter.core import Config
from kana_rewriter.tsf_edit import edit_probe_path as probe_path


FIELD = Focus((1, 2, 3), (10,), 4)


def event(kind, **values):
    return {**dict(kind=kind, pid=3, tid=4, hwnd=2, tick=100, key=13,
                   active=0, modifiers=0, hr=0, generation=1,
                   composition_tick=90, text="さんぽ", commit_id=1, revision=185), **values}


def commit_events():
    return [event(2, tick=0), event(8, key=83), event(3, active=1), event(8), event(3), event(4)]


class SettingsTests(unittest.TestCase):
    def test_opt_in_and_backend_validation(self):
        self.assertFalse(Config().auto_replace_on_ime_commit)
        Config(auto_replace_on_ime_commit=True)
        for options in ({"auto_replace_on_ime_commit": 1},
                        {"auto_replace_on_ime_commit": "true"},
                        {"auto_replace_on_ime_commit": True, "edit_backend": "clipboard"},
                        {"tsf_edit_path": None}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                Config(**options)

    def test_settings_load_and_dll_path_resolves_relative_to_config(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            path.write_text('auto_replace_on_ime_commit = true\ntsf_edit_path = "monitor.dll"\n', encoding="utf-8")
            config = Config.load(str(path))
            self.assertTrue(config.auto_replace_on_ime_commit)
            self.assertEqual(config.tsf_edit_path, str(Path(directory) / "monitor.dll"))

    @unittest.skipUnless(sys.platform == "win32", "Windows")
    def test_cli_enable_and_disable_override_saved_setting(self):
        from kana_rewriter.__main__ import main
        for saved, switch in ((False, "--auto-replace-on-ime-commit"),
                              (True, "--no-auto-replace-on-ime-commit")):
            with patch.object(sys, "argv", ["kana_rewriter", "--config", "config.toml", switch,
                                             "--benchmark-source", "さんぽ", "--benchmark-result", "散歩"]), \
                    patch("kana_rewriter.__main__.Config.load", return_value=Config(auto_replace_on_ime_commit=saved)), \
                    patch("kana_rewriter.__main__.run_windows", return_value=0) as run, patch("builtins.print"):
                self.assertEqual(main(), 0)
            self.assertEqual(run.call_args.args[1].auto_replace_on_ime_commit, not saved)


@unittest.skipUnless(sys.platform == 'win32', 'Windows UIA metadata')
class FocusIdentityTests(unittest.TestCase):
    def test_child_changes_preserve_document_identity_and_readonly_is_rechecked(self):
        from kana_rewriter.auto_ime import FocusReader
        reader = FocusReader.__new__(FocusReader)
        reader.automation = automation = Mock()
        reader.checked = 3
        reader.last_focus = None
        first, second, owner, pattern, value = Mock(), Mock(), Mock(), Mock(), Mock()
        first.GetRuntimeId.return_value = (10,)
        second.GetRuntimeId.return_value = (20,)
        owner.GetRuntimeId.return_value = (100,)
        automation.client.GetFocusedElement.side_effect = [first, second, second, second]
        automation.client.ControlViewWalker.GetParentElement.return_value = owner
        automation.pattern.side_effect = lambda element, name: (
            pattern if element is owner and name == 'TextPattern' else
            value if element is owner and name == 'ValuePattern' else None)
        pattern.DocumentRange.GetAttributeValue.return_value = False
        value.CurrentIsReadOnly = False
        with patch('kana_rewriter.direct_win32.window_identity', return_value=(1, 2, 3)), \
                patch('kana_rewriter.winapi.user.GetWindowThreadProcessId', return_value=4), \
                patch('kana_rewriter.direct_uia.property_values', return_value=dict(
                    IsPassword=False, IsEnabled=True, HasKeyboardFocus=True)):
            original = reader.read()
            self.assertEqual(original.runtime, (100,))
            self.assertEqual(reader.read(), original)
            value.CurrentIsReadOnly = True
            self.assertIsNone(reader.read())


class NativeContextStateTests(unittest.TestCase):
    def state(self):
        state = CommitState()
        state.track(FIELD, 1)
        state.observe([event(2, tick=10)], 10)
        return state

    def candidate(self, **updates):
        return event(4, commit_id=1, revision=185, **updates)

    def test_runtime_change_keeps_queued_commit_and_inflight_result(self):
        state = self.state()
        state.track(Focus(FIELD.target, (-109666,), FIELD.tid), 110)
        state.observe([self.candidate()], 110)
        commit = state.take(110)
        self.assertIsNotNone(commit)
        self.assertEqual(state.accept_since, 10)
        self.assertTrue(state.begin(commit))
        state.track(FIELD, 120)
        self.assertTrue(state.valid(commit))

    def test_actual_context_change_on_same_hwnd_invalidates_old_result(self):
        state = self.state()
        state.observe([self.candidate()], 100)
        commit = state.take(100)
        state.begin(commit)
        state.observe([event(2, generation=2, tick=110)], 110)
        self.assertFalse(state.valid(commit))
        state.finish(120)
        state.observe([self.candidate(tick=150, composition_tick=130)], 150)
        self.assertIsNone(state.take(150))
        state.observe([self.candidate(generation=2, tick=160, composition_tick=130)], 160)
        self.assertIsNotNone(state.take(160))

    def test_context_after_candidate_in_same_batch_discards_candidate(self):
        state = self.state()
        state.observe([self.candidate(), event(2, generation=2, tick=110)], 110)
        self.assertIsNone(state.take(110))

    def test_context_and_native_range_are_required(self):
        state = CommitState()
        state.track(FIELD, 1)
        state.observe([self.candidate()], 100)
        self.assertIsNone(state.take(100))
        state.observe([event(2, tick=10), event(4, commit_id=0, revision=0)], 100)
        self.assertIsNone(state.take(100))

    def test_real_target_change_loss_and_input_still_reject(self):
        for change in ('target', 'loss', 'key', 'unavailable'):
            with self.subTest(change=change):
                state = self.state()
                state.observe([self.candidate()], 100)
                commit = state.take(100)
                state.begin(commit)
                if change == 'target':
                    state.track(Focus((1, 9, 3), FIELD.runtime, FIELD.tid), 110)
                elif change == 'loss':
                    state.resync(110)
                elif change == 'key':
                    state.observe([event(8, tick=110)], 110)
                else:
                    state.track(None, 110)
                self.assertFalse(state.valid(commit))


class StateTests(unittest.TestCase):
    def test_converted_commit_is_not_queued(self):
        for text in ('コーヒーをのむ', '今日はいいてんき'):
            with self.subTest(text=text):
                state = CommitState()
                state.track(FIELD, 1)
                state.observe([event(2, tick=10), event(4, text=text)], 100)
                self.assertIsNone(state.take(100))

    def setUp(self):
        self.state = CommitState()
        self.state.track(FIELD)
        self.state.observe([event(2, tick=0)], 0)

    def test_field_runtime_change_logs_identity_without_relaxing_safety(self):
        changed = Focus(FIELD.target, (99,), FIELD.tid)
        with self.assertLogs('kana_rewriter.auto_ime', level='DEBUG') as logs:
            self.state.track(changed, 110)
        self.assertIn('TSF入力先のUIA表現変更:', '\n'.join(logs.output))
        self.assertEqual(self.state.accept_since, 0)
        self.assertEqual(self.state.focus, changed)

    def test_commit_before_focus_acceptance_logs_actual_rejection(self):
        self.state.observe([event(2, tick=110)], 110)
        with self.assertLogs('kana_rewriter.auto_ime', level='DEBUG') as logs:
            self.state.observe([event(4, tick=120, composition_tick=100)], 120)
        self.assertIn('TSF確定破棄: 確定開始が受付期間外', '\n'.join(logs.output))
        self.assertIsNone(self.state.take(120))

    def test_commit_delivered_once_and_uncommitted_idle_does_not_trigger(self):
        self.state.observe(commit_events()[:-1], 100)
        self.assertIsNone(self.state.take(500))
        self.state.observe([event(4)], 500)
        commit = self.state.take(500)
        self.assertEqual(commit.text, "さんぽ")
        self.assertEqual(commit.focus, FIELD)
        self.assertIsNone(self.state.take(500))

    def test_ctrl_enter_commit_is_delivered_without_replacement(self):
        self.state.observe(commit_events()[:-1] + [event(4, modifiers=1)], 100)
        self.assertIsNone(self.state.take(500))

    def test_cancellation_and_notice_from_previous_field_do_not_trigger(self):
        self.state.observe(commit_events()[:-1] + [event(5)], 100)
        self.assertIsNone(self.state.take(100))
        self.state.track(Focus((1, 2, 3), (20,), 4), 110)
        self.state.observe([event(2, tick=110)], 110)
        self.state.observe([event(4)], 100)
        self.assertIsNone(self.state.take(100))

    def test_field_switch_invalidates_old_inference_even_on_same_hwnd(self):
        self.state.observe(commit_events(), 100)
        commit = self.state.take(100)
        self.assertTrue(self.state.begin(commit))
        self.assertTrue(self.state.valid(commit))
        self.state.track(Focus((1, 9, 3), (99,), FIELD.tid))
        self.assertFalse(self.state.valid(commit))

    def test_editing_input_after_capture_invalidates_inference(self):
        for kind in (2, 3, 4, 5, 6, 7, 8, 9):
            state = CommitState()
            state.track(FIELD)
            state.observe(commit_events(), 100)
            commit = state.take(100)
            self.assertTrue(state.begin(commit))
            state.observe([event(kind, active=1 if kind == 3 else 0)], 110)
            self.assertFalse(state.valid(commit))
            self.assertIsNone(state.take(110))

    def test_idle_notifications_and_modifier_keys_preserve_pending_and_inference(self):
        for notice in ([event(3, active=0)], [event(8, key=0x10)],
                       [event(8, key=0xA1)], [event(8, key=0x11)],
                       [event(8, key=0x12)], [event(8, key=0x5B)]):
            with self.subTest(notice=notice):
                state = CommitState()
                state.track(FIELD)
                state.observe(commit_events(), 100)
                state.observe(notice, 110)
                commit = state.take(110)
                self.assertIsNotNone(commit)
                self.assertTrue(state.begin(commit))
                state.observe(notice, 120)
                self.assertTrue(state.valid(commit))

    def test_modifier_shortcut_and_new_composition_still_cancel(self):
        for notices in ([event(8, key=0x11), event(8, key=ord('V'))],
                        [event(3, active=1), event(3, active=0)],
                        [event(8, key=0x0D)], [event(8, key=0x25)]):
            with self.subTest(notices=notices):
                state = CommitState()
                state.track(FIELD)
                state.observe(commit_events(), 100)
                commit = state.take(100)
                self.assertTrue(state.begin(commit))
                state.observe(notices, 110)
                self.assertFalse(state.valid(commit))

    def test_notices_from_other_process_or_thread_do_not_cancel(self):
        self.state.observe(commit_events(), 100)
        commit = self.state.take(100)
        self.assertTrue(self.state.begin(commit))
        self.state.observe([event(3, active=1, tid=99), event(8, pid=99)], 110)
        self.assertTrue(self.state.valid(commit))

    def test_focus_error_suspends_delivery_then_same_field_recovers(self):
        self.state.observe(commit_events(), 100)
        self.assertEqual(self.state.focus_failed(110), FIELD)
        self.assertIsNone(self.state.take(120))
        self.state.track(FIELD, 140)
        commit = self.state.take(140)
        self.assertTrue(self.state.begin(commit))
        self.state.focus_failed(150)
        self.assertFalse(self.state.valid(commit))
        self.state.track(FIELD, 180)
        self.assertTrue(self.state.valid(commit))

    def test_valid_waits_for_focus_recovery_before_authorizing_edit(self):
        self.state.observe(commit_events(), 100)
        commit = self.state.take(100)
        self.assertTrue(self.state.begin(commit))
        self.state.focus_failed(110)
        entered, done = threading.Event(), threading.Event()
        results = []
        def validate():
            entered.set()
            results.append(self.state.valid(commit, focus_wait=2))
            done.set()
        worker = threading.Thread(target=validate)
        worker.start()
        try:
            self.assertTrue(entered.wait(1))
            self.assertFalse(done.wait(.02))
            self.state.track(FIELD, 140)
            self.assertTrue(done.wait(1))
            self.assertEqual(results, [True])
        finally:
            self.state.close()
            worker.join(2)

    def test_persistent_focus_failure_or_confirmed_switch_cannot_recover_result(self):
        for recovery in (None, Focus((1, 9, 3), (99,), FIELD.tid), 'timeout', 'late'):
            with self.subTest(recovery=recovery):
                state = CommitState()
                state.track(FIELD)
                state.observe(commit_events(), 100)
                commit = state.take(100)
                self.assertTrue(state.begin(commit))
                state.focus_failed(110)
                if recovery == 'timeout':
                    self.assertIsNone(state.focus_failed(110 + FOCUS_RETRY_MS))
                elif recovery == 'late':
                    state.track(FIELD, 110 + FOCUS_RETRY_MS)
                else:
                    state.track(recovery, 140)
                state.track(FIELD, 500)
                self.assertFalse(state.valid(commit))

    def test_new_ime_input_during_focus_retry_still_invalidates_result(self):
        self.state.observe(commit_events(), 100)
        commit = self.state.take(100)
        self.assertTrue(self.state.begin(commit))
        self.state.focus_failed(110)
        self.state.observe([event(3, active=1)], 120)
        self.state.track(FIELD, 140)
        self.assertFalse(self.state.valid(commit))

    def test_manual_action_discards_pending_auto_and_notifications_while_busy(self):
        self.state.observe(commit_events(), 100)
        self.state.begin()
        self.assertIsNone(self.state.take(100))
        self.state.observe(commit_events(), 110)
        self.state.finish(110)
        self.assertIsNone(self.state.take(110))
        self.state.observe([event(4)], 120)
        self.assertIsNone(self.state.take(120))

    def test_stale_non_enter_and_late_key_events_are_rejected(self):
        for events, now in ((commit_events(), 2000),
                            (commit_events()[:-1] + [{**event(4), "key": 0}], 100),
                            (commit_events() + [event(8)], 100)):
            self.state.observe(events, now)
            self.assertIsNone(self.state.take(now))

    def test_close_permanently_invalidates_pending_result(self):
        self.state.observe(commit_events(), 100)
        commit = self.state.take(100)
        self.state.close()
        self.assertFalse(self.state.valid(commit))
        self.assertFalse(self.state.begin())
        self.state.finish(110)
        self.state.observe(commit_events(), 100)
        self.assertIsNone(self.state.take(100))

    def test_composition_started_in_old_field_is_rejected_even_if_commit_is_new(self):
        self.state.observe([event(2, tick=500)], 500)
        self.state.observe(commit_events(), 600)
        self.assertIsNone(self.state.take(600))
        self.state.observe([event(4, tick=600, composition_tick=400)], 600)
        self.assertIsNone(self.state.take(600))
        self.state.observe([event(2, tick=500)], 500)
        self.state.observe([event(4, tick=700, composition_tick=650)], 700)
        self.assertEqual(self.state.take(700).text, "さんぽ")

    def test_native_candidate_does_not_require_replaying_keys_or_edit_history(self):
        self.state.observe([event(4)], 100)
        self.assertEqual(self.state.take(100).text, "さんぽ")

    def test_composition_started_while_busy_is_not_replayed_after_finish(self):
        self.state.begin()
        self.state.observe([event(3, active=1)], 100)
        self.state.finish(200)
        self.state.observe([event(4, tick=300, composition_tick=150)], 300)
        self.assertIsNone(self.state.take(300))
        self.state.observe([event(4, tick=400, composition_tick=350)], 400)
        self.assertIsNotNone(self.state.take(400))


@unittest.skipUnless(sys.platform == "win32", "Windows")
class WatcherTests(unittest.TestCase):
    def test_reported_commit_runtime_round_trip_is_not_drained_away(self):
        reader, probe = Mock(), Mock()
        probe.start.return_value = probe
        probe.close.return_value = True
        probe.dropped.return_value = 0
        monitor = AutoImeMonitor(Config(), Mock(),
                                 reader_factory=lambda: reader, probe_factory=lambda *args: probe)
        changed = Focus(FIELD.target, (-109666,), FIELD.tid)
        reader.now.return_value = 1
        reads, delivered = 0, []
        def read():
            nonlocal reads
            reads += 1
            reader.now.return_value = [1, 110, 120, 130][reads - 1]
            if reads == 3:
                commit = monitor.state.take(120)
                self.assertIsNotNone(commit)
                self.assertTrue(monitor.begin(commit))
                delivered.append(commit)
            if reads == 4:
                self.assertTrue(monitor.state.valid(delivered[0]))
                monitor.stopping.set()
            return changed if reads == 2 else FIELD
        reader.read.side_effect = read
        probe.drain.side_effect = [
            [event(1, tick=1), event(2, tick=1)],
            [event(8), event(3), event(4, commit_id=1, revision=185)], [], []]
        with patch.dict(sys.modules, {'comtypes': Mock()}), \
                patch.object(monitor.stopping, 'wait', return_value=False):
            monitor._run()
        self.assertIsNone(monitor.error)
        self.assertEqual(len(delivered), 1)
        self.assertEqual(delivered[0].text, 'さんぽ')
        probe.start.assert_called_once()
        self.assertEqual(probe.drain.call_count, 4)

    @unittest.skipUnless(probe_path().is_file(), 'Build TSF DLL first')
    def test_slow_focus_reader_does_not_overflow_native_queue(self):
        from tests.test_tsf_probe import Fixture
        pause, blocked, release = threading.Event(), threading.Event(), threading.Event()
        class Reader:
            current = None
            def read(self):
                if pause.is_set():
                    blocked.set()
                    release.wait(5)
                return self.current
            def now(self): return tick_count()
        reader = Reader()
        with Fixture() as fixture, self.assertLogs('kana_rewriter.auto_ime', level='DEBUG') as logs:
            reader.current = Focus((fixture.hwnd, 0, fixture.pid), (1,), fixture.tid)
            monitor = AutoImeMonitor(Config(), Mock(), reader_factory=lambda: reader).start()
            def wait_log(fragment, count=1):
                deadline = time.monotonic() + 4
                while time.monotonic() < deadline:
                    if sum(fragment in r.getMessage() for r in logs.records[:]) >= count:
                        return
                    time.sleep(.01)
                self.fail(str([r.getMessage() for r in logs.records]))
            try:
                wait_log('context pid=')
                pause.set()
                self.assertTrue(blocked.wait(2))
                fixture.command('begin')
                for _ in range(80):
                    fixture.command('update')
                pause.clear()
                release.set()
                self.assertFalse(any('監視を再接続' in r.getMessage() for r in logs.records))
                self.assertIsNone(monitor.error)
                self.assertTrue(monitor.thread.is_alive())
                self.assertFalse(monitor.state.closed)
                fixture.command('cancel')
                fixture.command('reset')
                fixture.command('begin')
                fixture.command('commit')
                wait_log('commit_candidate pid=')
                self.assertIsNone(monitor.error)
            finally:
                pause.clear()
                release.set()
                monitor.close()

    def test_overflow_discards_batch_invalidates_old_edit_and_accepts_next_input(self):
        self.check_reconnection('overflow')

    def test_transport_error_invalidates_old_edit_and_accepts_next_input(self):
        for operation in ('drain', 'dropped', 'detached'):
            with self.subTest(operation=operation):
                self.check_reconnection(operation)

    def check_reconnection(self, failure):
        reader, old_probe, new_probe = Mock(), Mock(), Mock()
        reader.now.return_value = 100
        old_probe.start.return_value = old_probe
        new_probe.start.return_value = new_probe
        old_probe.close.return_value = new_probe.close.return_value = True
        old_probe.dropped.return_value = 7
        if failure not in ('overflow', 'detached'):
            getattr(old_probe, failure).side_effect = RuntimeError('transport')
        new_probe.dropped.return_value = 0
        old_probe.drain.return_value = [event(4, text='欠落したバッチ')]
        if failure == 'detached':
            old_probe.dropped.return_value = 0
            old_probe.drain.return_value.append(event(7))
        new_probe.drain.side_effect = [
            [event(1), event(2, tick=130), event(4, tick=155, composition_tick=110, text='ふるいにゅうりょく'),
             event(4, tick=155, composition_tick=150, text='あたらしいにゅうりょく')], []]
        factory = Mock(side_effect=[old_probe, new_probe])
        monitor = AutoImeMonitor(Config(), Mock(), reader_factory=lambda: reader, probe_factory=factory)
        monitor.state.track(FIELD, 0)
        monitor.state.observe([event(2, tick=0), event(4)], 100)
        previous_edit = monitor.state.take(100)
        observed, reads = [], 0
        def read():
            nonlocal reads
            reads += 1
            reader.now.return_value = 100 + reads * 30
            if reads == 2:
                self.assertFalse(monitor.state.valid(previous_edit))
                self.assertIsNone(monitor.state.pending)
                self.assertFalse(monitor.state.closed)
            if reads == 3:
                observed.append(monitor.state.take(190))
                monitor.stopping.set()
            return FIELD
        reader.read.side_effect = read
        with patch.dict(sys.modules, {'comtypes': Mock()}), \
                patch.object(monitor.stopping, 'wait', return_value=False), \
                self.assertLogs('kana_rewriter.auto_ime', level='WARNING') as logs:
            monitor._run()
        self.assertIsNone(monitor.error)
        self.assertEqual(observed[0].text, 'あたらしいにゅうりょく')
        self.assertEqual(factory.call_count, 2)
        old_probe.start.assert_called_once()
        old_probe.close.assert_called_once()
        new_probe.start.assert_called_once()
        self.assertIn('監視を再接続', logs.output[0])

    def test_overflow_does_not_reconnect_when_detach_is_uncertain(self):
        reader, probe = Mock(), Mock()
        reader.read.return_value = FIELD
        reader.now.return_value = 100
        probe.start.return_value = probe
        probe.close.return_value = False
        probe.drain.return_value = []
        probe.dropped.return_value = 1
        factory = Mock(return_value=probe)
        monitor = AutoImeMonitor(Config(), Mock(), reader_factory=lambda: reader, probe_factory=factory)
        with patch.dict(sys.modules, {'comtypes': Mock()}), \
                self.assertLogs('kana_rewriter.auto_ime', level='WARNING'):
            monitor._run()
        self.assertIn('解除を確認できません', str(monitor.error))
        self.assertEqual(factory.call_count, 1)

    def test_transient_focus_exception_keeps_subscription_and_wakes_on_recovery(self):
        reader, probe, wake = Mock(), Mock(), Mock()
        probe.start.return_value = probe
        probe.close.return_value = True
        probe.dropped.return_value = 0
        monitor = AutoImeMonitor(Config(auto_replace_on_ime_commit=True), wake,
                                 reader_factory=lambda: reader, probe_factory=lambda *args: probe)
        now, reads = 100, 0
        observations = []
        reader.now.side_effect = lambda: now

        def read():
            nonlocal now, reads
            reads += 1
            now += 30
            if reads == 2:
                raise RuntimeError('temporary UIA error')
            if reads == 3:
                observations.append((monitor.state.focus, monitor.state.focus_failed_since))
            if reads == 4:
                observations.append((monitor.state.focus, monitor.state.focus_failed_since))
                monitor.stopping.set()
            return FIELD

        reader.read.side_effect = read
        probe.drain.side_effect = [[event(1)], [], [], []]
        # Run the observer loop deterministically without OS hooks or COM calls.
        with patch.dict(sys.modules, {'comtypes': Mock()}), \
                patch.object(monitor.stopping, 'wait', return_value=False):
            monitor._run()
        self.assertIsNone(monitor.error)
        self.assertEqual(observations, [(FIELD, 160), (FIELD, None)])
        probe.start.assert_called_once()
        probe.close.assert_called_once()  # shutdown only, no detach on the error
        self.assertEqual(wake.call_count, 2)  # attached notification and recovery

    @unittest.skipUnless(probe_path().is_file(), "Build TSF DLL first")
    def test_real_observer_can_follow_two_processes_and_detach(self):
        from tests.test_tsf_probe import Fixture
        class Reader:
            current = None
            def read(self): return self.current
            def now(self): return tick_count()
        reader = Reader()
        with Fixture() as first, Fixture() as second, self.assertLogs("kana_rewriter.auto_ime", level="DEBUG") as logs:
            reader.current = Focus((first.hwnd, first.hwnd, first.pid), (1,), first.tid)
            monitor = AutoImeMonitor(Config(auto_replace_on_ime_commit=True), Mock(), reader_factory=lambda: reader).start()
            def wait_context(pid):
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    if any(f"context pid={pid}" in record.getMessage() for record in logs.records[:]):
                        return
                    time.sleep(.01)
                self.fail(str([record.getMessage() for record in logs.records]))
            try:
                wait_context(first.pid)
                reader.current = Focus((second.hwnd, second.hwnd, second.pid), (2,), second.tid)
                wait_context(second.pid)
                self.assertIsNone(monitor.error)
            finally:
                monitor.close()
            self.assertFalse(monitor.thread.is_alive())

    def test_following_threads_reuses_dll_and_closes_old_subscription(self):
        class Reader:
            current = FIELD
            def read(self): return self.current
            def now(self): return tick_count()
        class Probe:
            tid = 0
            def __init__(self): self.starts, self.closes, self.events = [], [], []
            def start(self):
                self.starts.append(self.tid)
                self.events = [{**event(1), "tid": self.tid, "tick": tick_count()}]
                return self
            def drain(self):
                events, self.events = self.events, []
                return events
            def dropped(self): return 0
            def close(self): self.closes.append(self.tid); return True
        reader, probe, wake = Reader(), Probe(), Mock()
        factory = Mock(return_value=probe)
        monitor = AutoImeMonitor(Config(auto_replace_on_ime_commit=True), wake,
                                 reader_factory=lambda: reader, probe_factory=factory).start()
        def wait_until(predicate):
            deadline = time.monotonic() + 2
            while not predicate() and time.monotonic() < deadline: time.sleep(.01)
            self.assertTrue(predicate())
        try:
            wait_until(lambda: probe.starts == [4])
            reader.current = Focus(FIELD.target, (99,), 4)
            wait_until(lambda: monitor.state.focus == reader.current)
            self.assertEqual(probe.starts, [4])
            reader.current = Focus((8, 9, 10), (77,), 11)
            wait_until(lambda: probe.starts == [4, 11])
            self.assertIn(4, probe.closes)
        finally:
            monitor.close()
        self.assertFalse(monitor.thread.is_alive())
        self.assertEqual(factory.call_count, 1)
        self.assertIn(11, probe.closes)

    def test_missing_dll_fails_startup_without_monitor_thread_leak(self):
        monitor = AutoImeMonitor(Config(auto_replace_on_ime_commit=True), Mock(),
                                 probe_factory=Mock(side_effect=RuntimeError("missing DLL")))
        with self.assertRaisesRegex(RuntimeError, "missing DLL"):
            monitor.start()
        self.assertFalse(monitor.thread.is_alive())


@unittest.skipUnless(sys.platform == "win32", "Windows")
class NormalLoopTests(unittest.TestCase):
    def run_loop(self, commit=True, valid=True, manual=False, failure=None, capture_failure=None, close_failure=None,
                 with_preview=False):
        from kana_rewriter.__main__ import run_windows
        from kana_rewriter import winapi as win
        calls = 0
        def messages(pointer, *args):
            nonlocal calls
            calls += 1
            message = ctypes.cast(pointer, ctypes.POINTER(win.W.MSG)).contents
            if calls == 1 and manual:
                message.message, message.wParam = 0x0312, 1
                return 1
            if calls == 1 or calls == 2 and manual:
                return 0
            message.message, message.wParam = 0x0312, 3
            return 1
        state = CommitState()
        state.track(FIELD)
        state.observe(commit_events(), 100)
        notice = state.take(100)
        future = Mock()
        future.done.return_value = True
        future.result.return_value = ("散歩", .01)
        with patch.object(win.user, "RegisterHotKey", return_value=1), \
                patch.object(win.user, "UnregisterHotKey"), \
                patch.object(win.user, "PeekMessageW", side_effect=messages), \
                patch.object(win, "MessageWaiter"), \
                patch("kana_rewriter.auto_ime.AutoImeMonitor") as monitor, \
                patch("kana_rewriter.direct.Desktop") as desktop, \
                patch('kana_rewriter.tsf_edit.TsfCommitEditor') as tsf_editor, \
                patch('kana_rewriter.preview.LivePreview') as preview, \
                patch("kana_rewriter.__main__.ThreadPoolExecutor") as pool, \
                patch("kana_rewriter.__main__.apply_result", return_value=True) as apply, patch("builtins.print"):
            monitor.return_value.close.side_effect = close_failure
            monitor.return_value.take.return_value = notice if commit and not manual else None
            monitor.return_value.begin.return_value = True
            monitor.return_value.valid.side_effect = [True, valid]
            pool.return_value.submit.return_value = future
            def submit(*args):
                if with_preview:
                    preview.return_value.pause.assert_called_once()
                return future
            pool.return_value.submit.side_effect = submit
            tsf_editor.return_value.capture.side_effect = capture_failure
            tsf_editor.return_value.apply.return_value = True
            tsf_editor.return_value.apply.side_effect = failure
            from kana_rewriter.tsf_edit import RestartRequired
            expected_code = int(not manual and (isinstance(capture_failure,RestartRequired) or valid and isinstance(failure,RestartRequired)))
            settings=Config(auto_replace_on_ime_commit=True,hotkey_line="F8",
                            hotkey_quit="Ctrl+Alt+Q")
            if close_failure:
                with self.assertRaisesRegex(type(close_failure),str(close_failure)):
                    run_windows(Mock(),settings,preview=with_preview)
            else:
                self.assertEqual(run_windows(Mock(),settings,preview=with_preview),expected_code)
            if with_preview:
                preview.return_value.pause.assert_called_once()
                preview.return_value.resume.assert_called_once()
                preview.return_value.close.assert_called_once()
            else:
                preview.assert_not_called()
            if manual:
                desktop.return_value.capture.assert_called_once()
                apply.assert_called_once()
                tsf_editor.return_value.apply.assert_not_called()
            elif commit:
                tsf_editor.return_value.capture.assert_called_once()
                apply.assert_not_called()
                self.assertEqual(tsf_editor.return_value.apply.call_count, int(valid and capture_failure is None))
            self.assertEqual(win.user.UnregisterHotKey.call_count,win.user.RegisterHotKey.call_count)
            monitor.return_value.close.assert_called_once()
            desktop.return_value.close.assert_called_once()
            pool.return_value.shutdown.assert_called_once_with(wait=True,cancel_futures=True)

    def test_normal_startup_processes_commit_and_applies(self): self.run_loop()
    def test_auto_commit_preempts_preview_before_inference(self): self.run_loop(with_preview=True)
    def test_manual_conversion_preempts_preview_before_inference(self): self.run_loop(manual=True,with_preview=True)
    def test_capture_failure_resumes_preview(self):
        self.run_loop(capture_failure=RuntimeError('capture failed'),with_preview=True)
    def test_input_during_inference_prevents_application(self): self.run_loop(valid=False)
    def test_manual_shortcut_can_be_used_with_auto_enabled(self): self.run_loop(manual=True)
    def test_tsf_failure_does_not_fallback(self): self.run_loop(failure=RuntimeError('rejected'))
    def test_monitor_cleanup_failure_still_closes_executor_and_desktop(self):
        self.run_loop(close_failure=RuntimeError('close failed'))

    def test_tsf_capture_timeout_exits_and_closes(self):
        from kana_rewriter.tsf_edit import RestartRequired
        self.run_loop(capture_failure=RestartRequired('capture timeout'))

    def test_tsf_unknown_result_exits_and_closes(self):
        from kana_rewriter.tsf_edit import RestartRequired
        self.run_loop(failure=RestartRequired('unknown'))

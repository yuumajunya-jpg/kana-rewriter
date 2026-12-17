"""Live preview. UIA and the non-activating window live in a child."""
import multiprocessing
import threading
import time
import logging
from .core import ConversionCancelled, check_cancelled

from .preview_state import (PreviewStream, PreviewDisplay, PreviewGate, PreviewTarget,
                            preview_position, preview_region, stream_target)
from .tsf import NativeProbe, Packet
import ctypes as C


class PreviewFocusReader:
    """TSF attachment must not require UIA to expose the document text."""
    def __init__(self):
        from .direct_uia import Automation
        self.automation = Automation()

    def read(self):
        from .auto_ime import Focus
        from .direct_uia import property_values
        from .direct_win32 import window_identity
        from .winapi import user
        target = window_identity()
        element = self.automation.client.GetFocusedElement()
        if not element:
            return None
        values = property_values(self.automation, element,
                                 ('IsPassword', 'IsEnabled', 'HasKeyboardFocus', 'ControlType'))
        if values['IsPassword'] or not values['IsEnabled'] or not values['HasKeyboardFocus']:
            return None
        # Chromium may focus a text child while its Edit/Document owner remains
        # unchanged. Resolve that owner without requiring text retrieval via UIA.
        for _ in range(8):
            if values['ControlType'] in (50004, 50030):
                break
            element = self.automation.client.ControlViewWalker.GetParentElement(element)
            if not element:
                return None
            values = property_values(self.automation, element,
                                     ('IsPassword', 'IsEnabled', 'ControlType'))
            if values['IsPassword'] or not values['IsEnabled']:
                return None
        else:
            return None
        value = self.automation.pattern(element, 'ValuePattern')
        if value and value.CurrentIsReadOnly:
            return None
        runtime = tuple(element.GetRuntimeId())
        tid = user.GetWindowThreadProcessId(target[1], None)
        if not runtime or not tid or target != window_identity():
            return None
        return Focus(target, runtime, tid)


class PreviewPacket(C.Structure):
    _fields_ = (Packet._fields_
                + [(name, C.c_long) for name in ('left', 'top', 'right', 'bottom')]
                + [('position_valid', C.c_uint32),
                   ('before', C.c_wchar * 1024), ('after', C.c_wchar * 1024)])


class PreviewProbe(NativeProbe):
    packet_type = PreviewPacket
    protocol_version = 5

    def wait_for_events(self, timeout):
        return self.pump.wait_for_events(timeout)


def _read_snapshots(config, output, stop, reader_factory=PreviewFocusReader, identity=None):
    import logging
    from pathlib import Path
    import json
    from .direct_win32 import window_identity
    log = logging.getLogger(__name__)
    identity = identity or window_identity
    reader = reader_factory()
    directory = Path(__file__).resolve().parents[1] / 'build/tsf-preview'
    name = json.loads((directory / 'latest.json').read_text(encoding='utf-8-sig'))['dll']
    if Path(name).name != name or not name.endswith('.dll'):
        raise ValueError('Invalid preview DLL manifest')
    dll = directory / name
    probe = focus = snapshot = None
    rejected_target = None
    retry_at = 0
    stream = PreviewStream()
    composition_tick = None
    attach_deadline = None
    def publish(snapshot):
        with output['lock']:
            changed = snapshot != output.get('value', (0, None))[1]
            output['value'] = (time.monotonic(), snapshot)
        if changed and output.get('wake'):
            output['wake']()

    def close_probe():
        nonlocal probe
        if probe is not None:
            old_probe, probe = probe, None
            if not old_probe.close():
                raise RuntimeError('プレビューのTSF監視解除を確認できません')

    def recover_probe():
        nonlocal focus, composition_tick
        publish(None)
        stream.clear()
        composition_tick = None
        log.warning('プレビューのTSF通知を取得できません。監視を再接続します', exc_info=True)
        close_probe()
        focus = None

    try:
        while not stop.wait(0 if probe is not None else 0.016):
            try:
                events = probe.drain() if probe is not None and probe.wait_for_events(0.016) else []
            except (OSError, RuntimeError):
                recover_probe()
                continue
            try:
                target = identity()
            except Exception:
                target = None
            if (focus is None and rejected_target and target == rejected_target[0]
                    and time.monotonic() < retry_at):
                publish(None)
                continue
            context_changed = any(e['kind'] in (2, 7) for e in events)
            active_ticks = [e.get('composition_tick', 0) for e in events
                            if e['kind'] == 3 and e.get('active', 0) > 0]
            next_tick = active_ticks[-1] if active_ticks else composition_tick
            composition_changed = (composition_tick is not None and next_tick != composition_tick)
            # UIA is eligibility metadata, not the source of live text. Re-read
            # it at a window/TSF-context boundary; a slow provider must not gate
            # every keystroke in an already validated input context.
            if focus is None or target != focus.target or context_changed or composition_changed:
                if focus is None or target != focus.target or context_changed:
                    stream.clear()
                    composition_tick = None
                    publish(None)
                started = time.monotonic()
                try:
                    current = reader.read() if target is not None else None
                except Exception:
                    current = None
                    log.debug('プレビューの入力先検証失敗', exc_info=True)
                log.debug('プレビューの入力先検証: %.1fms', (time.monotonic() - started) * 1000)
            else:
                current = focus
            same_target = (current is not None and focus is not None
                           and current.target == focus.target and current.tid == focus.tid)
            if current != focus and not same_target:
                close_probe()
                events = []
                focus = None
                stream.clear()
                if current is not None:
                    candidate = (current.target, current.tid)
                    if candidate == rejected_target and time.monotonic() < retry_at:
                        continue
                    native = PreviewProbe(current.tid, str(dll))
                    try:
                        probe = native.start()
                        attach_deadline = time.monotonic() + 3
                    except OSError:
                        rejected_target, retry_at = candidate, time.monotonic() + 1
                        log.debug('プレビューのTSF監視を開始できません', exc_info=True)
                        continue
                    rejected_target = None
                    try:
                        events = probe.drain()
                    except (OSError, RuntimeError):
                        recover_probe()
                        continue
            if current and probe:
                try:
                    if any(e['kind'] == 7 for e in events):
                        raise RuntimeError('入力先がプレビューのTSF監視を終了しました')
                    if events:
                        attach_deadline = None
                    if attach_deadline is not None and time.monotonic() >= attach_deadline:
                        raise RuntimeError('プレビューのTSF監視開始がタイムアウトしました')
                    if probe.dropped():
                        raise RuntimeError('プレビューのTSF通知が欠落しました')
                except (OSError, RuntimeError):
                    if not events or any(e['kind'] == 7 for e in events):
                        rejected_target, retry_at = (current.target, current.tid), time.monotonic() + 1
                    recover_probe()
                    continue
                for event in events:
                    if event['pid'] == current.target[2] and event['hwnd'] == current.target[1]:
                        stream.observe(event)
                        if event['kind'] == 3 and event.get('active', 0) > 0:
                            composition_tick = event.get('composition_tick', 0)
                if events or current != focus:
                    snapshot = stream.snapshot(current, config)
            else:
                snapshot = None
            focus = current
            if current and snapshot is not None and events:
                try:
                    still_current = current.target == identity()
                except Exception:
                    still_current = False
                if not still_current:
                    stream.clear()
                    snapshot = None
                    close_probe()
                    focus = None
            publish(snapshot)
    finally:
        close_probe()


def _preview_window(config, connection, snapshot_reader=_read_snapshots, diagnostics=False):
    import sys
    import signal
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Parent owns console shutdown.
    if diagnostics:
        logging.basicConfig(level=logging.DEBUG, format='[診断] %(message)s')
    logging.getLogger('comtypes').setLevel(logging.WARNING)
    sys.coinit_flags = 0
    import comtypes  # Initialize the import-owned apartment on the main thread.
    from .preview_window import PreviewWindow
    shared = {'lock': threading.Lock(), 'value': (0, None), 'error': None}
    stop = threading.Event()
    def read():
        initialized = False
        try:
            comtypes.CoInitializeEx(0)
            initialized = True
            snapshot_reader(config, shared, stop)
        except Exception as exc:
            import traceback
            with shared['lock']:
                shared['value'] = (0, None)
                shared['error'] = traceback.format_exc()
            shared['wake']()
        finally:
            if initialized:
                comtypes.CoUninitialize()
    reader_thread = threading.Thread(target=read, name='preview-tsf', daemon=True)
    display = PreviewDisplay()
    gate = display.gate
    render_failed = False
    predictions = None
    prompt_window = None
    shown = None
    accepted = None
    idle = None
    idle_received = 0
    idle_accepted = None

    def choose(count):
        nonlocal shown, accepted, idle_accepted
        if not shown:
            return
        snapshot, base, parts, left = shown
        with shared['lock']:
            timestamp, current = shared['value']
        from .completion import Caret, Choice
        if isinstance(snapshot, Caret):
            if (current or idle != snapshot or time.monotonic() - idle_received > 0.5
                    or window.user.GetForegroundWindow() != snapshot.target[0]):
                return
            selected = Choice(snapshot.target, snapshot.tid, 0, '', left,
                              ''.join(parts[:count]), caret=snapshot)
            idle_accepted = snapshot.key
            shown = None
            predictions.update(None)
            window.hide()
            connection.send(('choice', selected))
            return
        # Layout or property-only notifications can update the position and tick
        # between painting and WM_HOTKEY. The session and full text must match.
        if (not current or current[0] != snapshot[0] or not current[6]
                or time.monotonic() - timestamp > 0.5
                or window.user.GetForegroundWindow() != snapshot[4]):
            return
        target, tid, _ = snapshot[5]
        selected = Choice(target, tid, current[6], snapshot[1].reading_text, left,
                          base + ''.join(parts[:count]))
        shown = None
        accepted = gate.generation
        predictions.update(None)
        window.hide()
        connection.send(('choice', selected))

    def poll():
        nonlocal render_failed, shown, idle, idle_received, idle_accepted, accepted
        try:
            now = time.monotonic()
            with shared['lock']:
                timestamp, snapshot = shared['value']
                error = shared['error']
                shared['error'] = None
            if error:
                connection.send(('error', error))
            if (snapshot is None or now - timestamp > 0.5
                    or window.user.GetForegroundWindow() != snapshot[4]):
                snapshot = None
            display.observe(snapshot, now)
            while connection.poll():
                generation, result = connection.recv()
                if generation == 'close':
                    stop.set()
                    window.close()
                    return
                if generation == 'caret':
                    idle, idle_received = result, now
                    if idle is None or idle.key != idle_accepted:
                        idle_accepted = None
                    continue
                if generation == 'choice_failed':
                    accepted = idle_accepted = None
                    continue
                if generation == 'refresh':
                    if result == gate.generation and display.completed < gate.generation:
                        gate.requested = False
                    continue
                display.accept(generation, result, now)
            parts = ()
            shown = None
            if predictions:
                from .completion import left_context
                if (not snapshot and idle and idle.key != idle_accepted
                        and now - idle_received < 0.5 and now - timestamp < 0.5
                        and window.user.GetForegroundWindow() == idle.target[0]):
                    left = left_context(idle.left, config.prediction_chars)
                    prompt = prompt_window.select((idle.target, idle.tid), left) if prompt_window else left
                    parts = predictions.update(idle.key, prompt)
                elif (snapshot and snapshot[6] and accepted != gate.generation
                        and gate.accepts(display.completed)
                        and snapshot[1].render(snapshot[1].target) == display.reading):
                    region = snapshot[1]
                    before = region.left.removesuffix(region.display_prefix)
                    left = left_context(before, config.prediction_chars)
                    prompt = left + display.result
                    if prompt_window:
                        prompt = prompt_window.select(snapshot[5][:2], prompt)
                    if config.completion_context_kv and config.completion_onnx_path:
                        parts = predictions.update(gate.generation, prompt, context=left)
                    else:
                        parts = predictions.update(gate.generation, prompt)
                else:
                    predictions.update(None)
                tid = (snapshot[5][1] if snapshot else idle.tid) if parts else None
                window.bind_choices(tid, len(parts))
            if parts or (snapshot and accepted != gate.generation and (display.result or display.reading)):
                try:
                    if not snapshot:
                        window.show('', idle.x, idle.y, '', parts)
                        shown = (idle, '', parts, left)
                    elif parts:
                        window.show(display.result, snapshot[2], snapshot[3], display.reading, parts)
                        shown = (snapshot, display.result, parts, left)
                    else:
                        window.show(display.result or '', snapshot[2], snapshot[3], display.reading)
                except OSError as exc:
                    window.hide()
                    if not render_failed:
                        connection.send(('error', f'プレビューの描画に失敗しました: {exc}'))
                    render_failed = True
                else:
                    render_failed = False
            else:
                window.hide()
                render_failed = False
            if gate.ready(now):
                connection.send((gate.generation, snapshot[1]))
                gate.requested = True
        except (EOFError, BrokenPipeError, OSError):
            stop.set()
            window.close()
        except Exception:
            import traceback
            try:
                connection.send(('error', traceback.format_exc()))
            finally:
                stop.set()
                window.close()
    window = PreviewWindow(poll)
    shared['wake'] = window.request_poll
    if getattr(config, 'completion_model_path', ''):
        from functools import partial
        from .completion import Predictions, PromptWindow, load_predictor
        if config.completion_adaptive_context and config.completion_model_path.lower().endswith('.onnx'):
            prompt_window = PromptWindow()
        window.choose = choose
        predictions = Predictions(config.completion_model_path, window.request_poll,
                                  partial(load_predictor, config),
                                  max_chars=config.completion_max_chars,
                                  split_punctuation=config.completion_split_punctuation)
    connection.send(('ready', window.hwnd))
    reader_thread.start()
    try:
        window.run()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        if predictions:
            predictions.close()
        reader_thread.join(timeout=3)
        connection.close()


class LivePreview:
    stale_after = 0.080
    notify_ui = None
    caret_source = None
    choice_failed = False

    def __init__(self, config, converter, pool):
        self.converter, self.pool = converter, pool
        self.stop = threading.Event()
        self.paused = threading.Event()
        self.request_lock = threading.Lock()
        self.cancel = None
        self.pause_revision = 0
        self.choice = None
        self.wake = None
        context = multiprocessing.get_context('spawn')
        self.connection, child = context.Pipe()
        self.process = context.Process(target=_preview_window, args=(config, child), daemon=True,
                                       kwargs={'diagnostics': logging.getLogger().isEnabledFor(logging.DEBUG)})
        try:
            self.process.start()
            child.close()
            if not self.connection.poll(8):
                raise RuntimeError('プレビューUIの起動を確認できませんでした')
            kind, detail = self.connection.recv()
            if kind != 'ready':
                raise RuntimeError('プレビューUI起動失敗: ' + str(detail))
            if config.completion_model_path:
                from ctypes import wintypes as W
                post = C.WinDLL('user32').PostMessageW
                post.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
                self.notify_ui = lambda: post(detail, 0x8001, 0, 0)
            self.thread = threading.Thread(target=self._run, name='preview-inference', daemon=True)
            self.thread.start()
        except BaseException:
            child.close()
            if self.process.pid is not None:
                if self.process.is_alive():
                    self.process.terminate()
                self.process.join(timeout=2)
            self.connection.close()
            raise

    def take_choice(self):
        with self.request_lock:
            choice, self.choice = self.choice, None
            return choice

    def pause(self):
        # Serialize admission with pause: no preview may slip in ahead of a commit.
        with self.request_lock:
            self.paused.set()
            if self.choice is not None:
                self.choice_failed = True
            self.choice = None
            self.pause_revision += 1
            if self.cancel is not None:
                self.cancel.set()

    def resume(self, *, choice_failed=False):
        with self.request_lock:
            self.choice_failed |= choice_failed
            self.paused.clear()

    def _convert(self, region, queued_at, cancel):
        started = time.monotonic()
        try:
            check_cancelled(cancel)
            result = self.converter.convert_selection(region.target, region.left, region.right,
                                                      cancel=cancel)
            check_cancelled(cancel)
            return result
        finally:
            logging.getLogger(__name__).debug('プレビュー推論: 待機=%.1fms / 推論=%.1fms',
                                              (started - queued_at) * 1000,
                                              (time.monotonic() - started) * 1000)

    def _run(self):
        pending = None
        protect_next = False
        latest = None
        retry_generation = -1
        last_caret = None
        sent_at = 0
        while not self.stop.is_set():
            try:
                # Wait for the next request or the running inference, without
                # adding a polling interval on either side of every conversion.
                if pending is not None:
                    finished.wait(0.01)
                readable = self.connection.poll(0 if pending else 0.01)
                if self.caret_source:
                    caret = None if self.paused.is_set() else self.caret_source()
                    now = time.monotonic()
                    if caret != last_caret or (caret and now - sent_at > 0.2):
                        self.connection.send(('caret', caret))
                        last_caret, sent_at = caret, now
                        self.notify_ui()
                while readable:
                    generation, region = self.connection.recv()
                    if generation == 'choice':
                        with self.request_lock:
                            if not self.paused.is_set():
                                self.choice = region
                            else:
                                self.choice_failed = True
                        if self.wake:
                            self.wake()
                    elif generation == 'error':
                        logging.getLogger(__name__).error('プレビュー: %s', region)
                    else:
                        with self.request_lock:
                            if self.paused.is_set():
                                retry_generation = max(retry_generation, generation)
                                latest = None
                            else:
                                latest = (self.pause_revision, generation, region)
                    readable = self.connection.poll()
                # A short intermediate result is useful during continuous typing.
                # Preempt only slow, superseded work, never two jobs in a row.
                if (pending is not None and latest and latest[1] > pending[0]
                        and not protect_next and not pending[1].done()
                        and not pending[2].is_set() and time.monotonic() - submitted >= self.stale_after):
                    pending[2].set()
                    protect_next = True
                if pending is not None and pending[1].done():
                    generation, future, cancel = pending
                    pending = None
                    try:
                        result = future.result()
                    except ConversionCancelled:
                        logging.getLogger(__name__).debug('プレビュー推論を中断')
                        result = ''
                    except Exception:
                        logging.getLogger(__name__).warning('プレビュー推論に失敗しました', exc_info=True)
                        result = ''
                    with self.request_lock:
                        publish = not cancel.is_set()
                        if self.cancel is cancel:
                            self.cancel = None
                    # Pipe I/O must not block the main thread's pause request.
                    if publish:
                        protect_next = False
                        self.connection.send((generation, result))
                        if self.notify_ui:
                            self.notify_ui()
                    elif not latest or latest[1] <= generation:
                        retry_generation = max(retry_generation, generation)
                refresh = -1
                failed_choice = False
                with self.request_lock:
                    if not self.paused.is_set():
                        failed_choice, self.choice_failed = self.choice_failed, False
                        if latest and latest[0] != self.pause_revision:
                            retry_generation = max(retry_generation, latest[1])
                            latest = None
                        if latest and pending is None:
                            _, generation, region = latest
                            latest = None
                            cancel = threading.Event()
                            self.cancel = cancel
                            finished = threading.Event()
                            submitted = time.monotonic()
                            future = self.pool.submit(self._convert, region, submitted, cancel)
                            future.add_done_callback(lambda _, done=finished: done.set())
                            pending = (generation, future, cancel)
                        refresh, retry_generation = retry_generation, -1
                if failed_choice:
                    self.connection.send(('choice_failed', None))
                    if self.notify_ui:
                        self.notify_ui()
                if refresh >= 0:
                    self.connection.send(('refresh', refresh))
                    if self.notify_ui:
                        self.notify_ui()
            except (EOFError, BrokenPipeError, OSError, RuntimeError):
                return

    def close(self):
        self.pause()
        self.stop.set()
        self.thread.join(timeout=1)
        try:
            self.connection.send(('close', None))
        except (EOFError, BrokenPipeError, OSError):
            pass
        self.process.join(timeout=4)
        if self.process.is_alive():
            self.process.terminate()
        self.process.join(timeout=2)
        self.connection.close()

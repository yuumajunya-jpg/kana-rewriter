import sys
import threading
import time
import unittest
from unittest.mock import Mock, patch

from kana_rewriter.completion import Caret, Choice, Predictions, blocks, left_context
from kana_rewriter.core import Config
from kana_rewriter.preview import _preview_window, PreviewTarget
from kana_rewriter.preview_window import PreviewWindow, inline_lines
from tests.test_auto_ime import FIELD


class CompletionTests(unittest.TestCase):
    def test_context_kv_reuses_only_committed_tokens_and_respects_merges(self):
        from types import SimpleNamespace
        from kana_rewriter.completion import Rinna
        try:
            import numpy as np
        except ImportError:
            self.skipTest('Optional ONNX dependency')
        model = Rinna.__new__(Rinna)
        model.config = SimpleNamespace(n_head=2, n_layer=1, n_embd=8,
                                       n_positions=1024, bos_token_id=1, eos_token_id=2)
        model.tokenizer = Mock(all_special_ids=[1, 2])
        tokens = {'ab': [3, 4], 'abX': [3, 4, 5], 'abY': [3, 4, 6],
                  'abc': [3, 7], 'ac': [3, 8], 'acY': [3, 8, 6]}
        model.tokenizer.encode.side_effect = lambda text, **kw: tokens[text]
        model.session = Mock()
        calls = []

        def run(_, feed):
            ids = feed['ids'][0].tolist()
            past = feed['past0'].flatten().tolist()
            calls.append((past, ids))
            self.assertEqual(feed['positions'][0, 0], len(past))
            return [np.eye(3)[[2]], np.array(past + ids)]

        model.session.run.side_effect = run
        for prompt in ('abX', 'abY', 'abc', 'acY'):
            list(model.generate(prompt, threading.Event(), prompt[:2]))
        self.assertEqual(calls, [
            ([], [1, 3, 4]), ([1, 3, 4], [5]), ([1, 3, 4], [6]),
            ([], [1, 3]), ([1, 3], [7]),
            ([], [1, 3, 8]), ([1, 3, 8], [6])])

    def test_small_preserves_repeated_words_across_caret(self):
        from types import SimpleNamespace
        from kana_rewriter.completion import Rinna
        model = Rinna.__new__(Rinna)
        model.config = SimpleNamespace(n_layer=12, n_positions=1024, bos_token_id=1, eos_token_id=2)
        model.session = None
        model.tokenizer = Mock(all_special_ids=[1, 2])
        model.tokenizer.encode.return_value = [3, 4]
        words = ['', '', '', '今後', 'ます', '。']
        model.tokenizer.decode.side_effect = lambda ids, **kw: ''.join(words[i] for i in ids)
        model._torch_tokens = Mock(return_value=[4, 5])
        self.assertEqual(list(blocks(model.generate('今後ます', threading.Event()))), ['ます', '。'])

    def test_only_xsmall_softly_discourages_recent_generated_tokens(self):
        from types import SimpleNamespace
        from kana_rewriter.completion import Rinna
        try:
            import numpy as np
        except ImportError:
            self.skipTest('Optional ONNX dependency')
        model = Rinna.__new__(Rinna)
        ids = [0, 1, 2]
        for layers, generated, score, expected in (
                (12, 2, 1.5, 1), (6, 1, 1.5, 1), (6, 2, 1.5, 0), (6, 2, 3., 1)):
            model.config = SimpleNamespace(n_layer=layers)
            logits = np.array([1., score, 0.])
            self.assertEqual(model._next_token(logits, ids, generated), expected)

    def test_word_extension_preserves_input_and_cache(self):
        from types import SimpleNamespace
        from kana_rewriter.completion import BundledTokenizer, Rinna
        try:
            import numpy as np
        except ImportError:
            self.skipTest('Optional ONNX dependency')
        model = Rinna.__new__(Rinna)
        model.config = SimpleNamespace(n_head=1, n_embd=2, n_layer=1,
                                       n_positions=1024, bos_token_id=1, eos_token_id=2)
        model.min_probability = 0.15
        tok = model.tokenizer = BundledTokenizer.__new__(BundledTokenizer)
        words = ['', '', '', '問題', 'あり', 'ませ', 'ありません', 'の']
        tok.all_special_ids = [1, 2]
        tok.backend = Mock()
        tok.backend.id_to_token.side_effect = words.__getitem__
        tok.backend.encode.side_effect = lambda s, **kw: SimpleNamespace(
            ids=[3] if s == '問題' else [3, 4, 5])
        tok.backend.decode.side_effect = lambda ids, **kw: ''.join(words[i] for i in ids)
        tok.prefixes = {'ありませ': [6]}
        model.session = Mock()
        model.session.run.side_effect = [
            [np.array([[0, 0, 0, 0, 0, 0, 5, 6]]), 'prefix'],
            [np.array([[0, 0, 9, 0, 0, 0, 0, 0]]), 'end']]
        self.assertEqual(list(model.generate('問題ありませ', threading.Event())), ['ん'])
        self.assertEqual(model.session.run.call_args_list[1].args[1]['ids'].tolist(), [[6]])
        self.assertIsNone(tok.extension('ありませ', np.array([10., 0, 0, 0, 0, 0, 0, 0]), .15))

    def test_prediction_settings(self):
        for value in (-0.1, 1.1, True, '0.5'):
            with self.assertRaises(ValueError):
                Config(completion_min_probability=value)
        for value in (0, 25, True, 2.5):
            with self.assertRaises(ValueError):
                Config(completion_max_chars=value)

    def test_completion_switch_disables_only_prediction(self):
        self.assertTrue(Config().completion_enabled)
        self.assertFalse(Config().completion_active)
        self.assertTrue(Config(completion_model_path='model').completion_active)
        disabled = Config(completion_model_path='model', completion_enabled=False)
        self.assertFalse(disabled.completion_active)
        self.assertTrue(disabled.preview_enabled)
        for value in (0, 1, 'false', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Config(completion_enabled=value)

    def test_adaptive_completion(self):
        self.assertEqual(list(blocks(['に', 'に行く。次'])), ['に', '行く。'])
        self.assertEqual(list(blocks(['あ' * 16])), ['あ' * 16])
        from kana_rewriter.completion import Rinna
        from types import SimpleNamespace
        try:
            import numpy as np
        except ImportError:
            self.skipTest('Optional ONNX dependency')
        model = Rinna.__new__(Rinna)
        model.config = SimpleNamespace(n_head=1, n_embd=2, n_layer=1)
        model.min_probability = 0.15
        model.session = Mock()
        model.session.run.side_effect = [
            [np.array([[1000] + [0]*9]), 'past'],
            [np.zeros((1, 10)), 'past']]
        ids = [1]
        tokens = model._onnx_tokens(ids, threading.Event())
        ids.append(next(tokens))
        self.assertEqual(ids, [1, 0])
        self.assertEqual(list(tokens), [])

    def test_onnx_stream_starts_fresh_after_cancellation(self):
        from types import SimpleNamespace
        from kana_rewriter.completion import Rinna
        from kana_rewriter.core import ConversionCancelled
        try:
            import numpy as np
        except ImportError:
            self.skipTest('Optional ONNX dependency')

        model = Rinna.__new__(Rinna)
        model.config = SimpleNamespace(n_head=2, n_layer=1, n_embd=8,
                                       n_positions=1024, bos_token_id=1, eos_token_id=2)
        model.tokenizer = Mock(all_special_ids=[1, 2])
        model.tokenizer.encode.return_value = [5]
        model.tokenizer.decode.side_effect = lambda ids, **kwargs: '朝' + 'に' * (len(ids)-2)
        model.session = Mock()
        model.session.run.side_effect = [
            [np.array([[0, 0, 0, 1]]), 'past'],
            [np.array([[0, 0, 0, 1]]), 'next'],
            [np.array([[0, 0, 1, 0]]), 'done'],
        ]
        cancel = threading.Event()
        stream = model.generate('朝', cancel)
        self.assertEqual(next(stream), 'に')
        self.assertEqual(next(stream), 'にに')
        cancel.set()
        with self.assertRaises(ConversionCancelled):
            next(stream)
        self.assertEqual(list(model.generate('朝', threading.Event())), [])
        first, second, fresh = [c.args[1] for c in model.session.run.call_args_list]
        self.assertEqual(first['positions'].tolist(), [[0, 1]])
        self.assertEqual(second['positions'].tolist(), [[2]])
        self.assertEqual(second['ids'].tolist(), [[3]])
        self.assertEqual(second['past0'], 'past')
        self.assertEqual(fresh['past0'].shape, (2, 1, 2, 0, 4))

    def test_cancelled_partial_prediction_is_not_reused(self):
        ready, release = threading.Event(), threading.Event()
        def partial_result():
            yield 'に'
            release.wait(2)
            yield 'に行く'
        model = Mock()
        model.generate.side_effect = [partial_result(), ['へ']]
        worker = Predictions('', ready.set, lambda _: model)
        try:
            worker.update(1, '散歩')
            self.assertTrue(ready.wait(2))
            self.assertEqual(worker.update(1), ('に',))
            ready.clear()
            worker.update(None)
            self.assertEqual(worker.update(2, '散歩'), ())
            release.set()
            self.assertTrue(ready.wait(2))
            self.assertEqual(worker.update(2), ('へ',))
        finally:
            release.set()
            worker.close()

    def test_backspace_reuses_only_completed_predictions(self):
        model = Mock()
        model.generate.side_effect = [['に', 'に行く'], ['ます']]
        changed = threading.Event()
        worker = Predictions('', changed.set, lambda _: model)
        try:
            worker.update(1, '散歩')
            # The last UI wake can precede the worker finishing the generator.
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                with worker.condition:
                    if worker.recent.get('散歩'):
                        break
                time.sleep(.005)
            changed.clear()
            self.assertEqual(worker.update(2, '散歩に行き'), ())
            self.assertTrue(changed.wait(2))
            self.assertEqual(worker.update(3, '散歩'), ('に', '行く'))
            self.assertEqual(model.generate.call_count, 2)
        finally:
            worker.close()

    def test_load_and_inference_errors_recover_without_new_input(self):
        ready = threading.Event()
        model = Mock()
        model.generate.side_effect = [RuntimeError('temporary'), ['散歩']]
        factory = Mock(side_effect=[OSError('loading'), model])
        with self.assertLogs('kana_rewriter.completion', level='WARNING'):
            worker = Predictions('', ready.set, factory)
            try:
                worker.update(1, '朝の')
                self.assertTrue(ready.wait(3))
                self.assertEqual(worker.update(1), ('散歩',))
                self.assertEqual(model.generate.call_count, 2)
            finally:
                worker.close()

    def test_caret_rejects_empty_stale_or_unrelated_samples(self):
        from kana_rewriter.tsf_edit import TsfCommitEditor
        editor = TsfCommitEditor('fixture', watch_chars=3)
        probe = editor.probe = Mock(started=True, tid=4, subscription=12)
        event = dict(hwnd=2, pid=3, tid=4, generation=1, commit_id=2, key=0xfffffff6,
                     modifiers=120, text='朝の散歩')
        probe.caret_event = (time.monotonic(), event)
        caret = editor.current_caret(FIELD.target)
        self.assertEqual((caret.x, caret.y), (-10, 120))
        self.assertIsNone(editor.current_caret((1, 9, 3)))
        probe.caret_event = (time.monotonic() - 2, event)
        self.assertIsNone(editor.current_caret(FIELD.target))
        probe.caret_event = (time.monotonic(), dict(event, text='abc   '))
        self.assertIsNone(editor.current_caret(FIELD.target))

    @unittest.skipUnless(sys.platform == 'win32', 'Windows TSF')
    def test_caret_only_inserts_suffix_and_never_replays_after_move(self):
        from kana_rewriter.tsf_edit import TsfCommitEditor
        editor = TsfCommitEditor('fixture', watch_chars=2)
        probe = editor.probe = Mock(started=True, tid=4, subscription=12)
        event = dict(hwnd=2, pid=3, tid=4, generation=1, commit_id=2, key=20,
                     modifiers=120, text='朝の散歩')
        probe.caret_event = (time.monotonic(), event)
        caret = editor.current_caret(FIELD.target)
        probe.replace.return_value = dict(success=True)
        choice = Choice(FIELD.target, 4, 0, '', '散歩', 'に行く', caret)
        with patch('kana_rewriter.direct_win32.window_identity', return_value=FIELD.target):
            self.assertTrue(editor.apply_choice(choice, 1, 2))
            probe.caret_event = (time.monotonic(), dict(event, commit_id=3))
            with self.assertRaises(RuntimeError):
                editor.apply_choice(choice, 2, 2)
        probe.finish_composition.assert_not_called()
        probe.replace.assert_called_once_with(dict(commit_id=2, revision=1), '朝の散歩', 'に行く', insert=True)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows preview')
    def test_idle_prediction_bypasses_conversion_and_yields_to_composition(self):
        window, connection = Mock(), Mock()
        window.user.GetForegroundWindow.return_value = 1
        caret = Caret(FIELD.target, 4, 10, 1, 7, '朝の散歩', 100, 200)
        shared = {}

        def reader(config, output, stop):
            shared['output'] = output
            output['value'] = (time.monotonic(), None)

        def run():
            poll = create.call_args.args[0]
            connection.poll.side_effect = [True, False]
            connection.recv.return_value = ('caret', caret)
            worker.return_value.update.return_value = ('に', '行く', '。')
            poll()
            worker.return_value.update.assert_called_once_with(caret.key, '散歩')
            window.show.assert_called_once_with('', 100, 200, '', ('に', '行く', '。'))
            window.choose(2)
            self.assertEqual(connection.send.call_args_list[-1].args[0],
                             ('choice', Choice(FIELD.target, 4, 0, '', '散歩', 'に行く', caret)))
            self.assertFalse(any(isinstance(c.args[0][0], int) for c in connection.send.call_args_list))
            connection.poll.side_effect = None
            connection.poll.return_value = False
            worker.return_value.update.return_value = ()
            live = PreviewTarget('朝の散歩', 'あ', '', reading_text='あ')
            shared['output']['value'] = (time.monotonic(), ('new', live, 1, 2, 1, (FIELD.target, 4, 1), 90))
            poll()
            window.show.assert_called_with('', 1, 2, 'あ')
            self.assertEqual(connection.send.call_args.args[0][1], live)

        window.run.side_effect = run
        with patch.dict(sys.modules, {'comtypes': Mock()}), \
                patch('kana_rewriter.preview.threading.Thread', side_effect=lambda target, **kw: Mock(start=target)), \
                patch('kana_rewriter.completion.Predictions') as worker, \
                patch('kana_rewriter.preview_window.PreviewWindow', return_value=window) as create:
            _preview_window(Config(completion_model_path='model', context_chars=2), connection, reader)

    def test_optional_punctuation_selection(self):
        from kana_rewriter.completion import separate_punctuation
        self.assertFalse(Config().completion_split_punctuation)
        with self.assertRaises(ValueError):
            Config(completion_split_punctuation='false')
        for mark in '。、！？!?':
            for n in range(5):
                parts = ('あ',)*n + ('です'+mark,)
                result = separate_punctuation(parts)
                self.assertEqual(''.join(result), ''.join(parts))
                self.assertEqual(result, ('あ',)*n + ('です',mark) if n<4 else parts)
        for parts in [(), ('。',), ('明日','です'), ('明日','です','。')]:
            self.assertEqual(separate_punctuation(parts),parts)

    def test_tokens_and_termination(self):
        self.assertEqual(list(blocks(['山', '山へ', '山へ行く', '山へ行く。', '山へ行く。次'])),
                         ['山', 'へ', '行く', '。'])
        self.assertEqual(list(blocks(['�', '朝', '朝 ', '朝 早く', '朝 早く\n'])), ['朝', ' 早く'])
        self.assertEqual(list(blocks(['先', '先' * 13], max_chars=12)), ['先'])
        self.assertEqual(left_context('前\r\n今日', 3), '\n今日')
        self.assertEqual(left_context('前', 0), '')

    def test_newest_prompt_replaces_waiting_prompt_and_suppresses_old_output(self):
        started, release, ready = threading.Event(), threading.Event(), threading.Event()
        calls = []

        class Model:
            def generate(self, prompt, cancel):
                calls.append(prompt)
                if prompt == 'first':
                    started.set()
                    release.wait(2)
                yield prompt

        worker = Predictions('', ready.set, lambda _: Model())
        try:
            worker.update(1, 'first')
            self.assertTrue(started.wait(2))
            worker.update(2, 'second')
            worker.update(3, 'third')
            release.set()
            self.assertTrue(ready.wait(2))
            self.assertEqual(worker.update(3), ('third',))
            self.assertEqual(calls, ['first', 'third'])
            self.assertEqual(worker.update(None), ())
        finally:
            release.set()
            worker.close()

    def test_inline_lines_mark_blocks_seams_and_labels_across_wraps(self):
        lines, width = inline_lines('散歩', ('に', '行き', 'ます'), 4, len)
        self.assertEqual(width, 4)
        self.assertEqual(lines, [
            ([(0, '散歩', 2, None, False), (2, 'に', 1, 0, True),
              (3, '行', 1, 1, True)], [(3, 'J')]),
            ([(0, 'き', 1, 1, False), (1, 'ます', 2, 2, True)],
             [(1, 'K'), (3, 'L')]),
        ])

    def test_inline_lines_label_only_first_four_blocks(self):
        lines, _ = inline_lines('', tuple('あいうえお'), 20, len)
        labels = [label for _, group in lines for label in group]
        self.assertEqual(labels, [(1, 'J'), (2, 'K'), (3, 'L'), (4, ';')])

    def test_candidate_published_before_generation_finishes(self):
        started, release, ready = threading.Event(), threading.Event(), threading.Event()

        class Model:
            def generate(self, prompt, cancel):
                yield '行き'
                started.set()
                release.wait(2)
                yield '行きます'

        wake = Mock(side_effect=ready.set)
        worker = Predictions('', wake, lambda _: Model())
        try:
            worker.update(1, '散歩に')
            self.assertTrue(started.wait(2))
            self.assertEqual(worker.update(1), ('行き',))
            wake.assert_called_once()
            ready.clear()
            release.set()
            self.assertTrue(ready.wait(2))
            self.assertEqual(worker.update(1), ('行き', 'ます'))
            self.assertEqual(wake.call_count, 2)
        finally:
            release.set()
            worker.close()

    def test_punctuation_is_published_with_text(self):
        for split, expected in [(False, ('です。',)), (True, ('です','。'))]:
            model = Mock()
            model.generate.return_value = ['です。']
            ready = threading.Event()
            worker = Predictions('', ready.set, lambda _: model, split_punctuation=split)
            try:
                worker.update(1, '今日は晴れ')
                self.assertTrue(ready.wait(2))
                self.assertEqual(worker.update(1), expected)
            finally:
                worker.close()

    def test_retry_extends_visible_prefix_without_replaying_it(self):
        ready = threading.Event()
        def failed():
            yield '行き'
            yield '行きます'
            raise RuntimeError('temporary')
        model = Mock()
        model.generate.side_effect = [failed(), ['行き', '行きます', '行きます。']]
        frames = []
        def wake():
            frames.append(worker.update(1))
            if frames[-1][-1] == '。':
                ready.set()
        with self.assertLogs('kana_rewriter.completion', level='WARNING'):
            worker = Predictions('', wake, lambda _: model)
            try:
                worker.update(1, '散歩に')
                self.assertTrue(ready.wait(2))
                self.assertEqual(frames, [('行き',), ('行き', 'ます'), ('行き', 'ます', '。')])
            finally:
                worker.close()

    @unittest.skipUnless(sys.platform == 'win32', 'Windows TSF')
    def test_choice_requires_exact_range_and_context(self):
        from kana_rewriter.tsf_edit import TsfCommitEditor
        editor = TsfCommitEditor('fixture')
        editor.probe = Mock()
        editor.probe.capture_context.return_value = ('朝の', '')
        editor.probe.finish_composition.return_value = dict(text='さんぽ', commit_id=3, revision=2)
        editor.probe.replace.return_value = dict(success=True, hr=0, mutated=True, state=3)
        choice = Choice(FIELD.target, FIELD.tid, 90, 'さんぽ', '朝の', '散歩に行く')
        with patch('kana_rewriter.direct_win32.window_identity', return_value=FIELD.target):
            self.assertTrue(editor.apply_choice(choice, 3, 64))
            editor.probe.capture_context.return_value = ('夜の', '')
            with self.assertRaises(RuntimeError):
                editor.apply_choice(choice, 4, 64)
            editor.probe.replace.assert_called_once_with(
                editor.probe.finish_composition.return_value, 'さんぽ', '散歩に行く')

    def test_hotkeys_only_while_visible_and_layout_specific_semicolon(self):
        window = PreviewWindow.__new__(PreviewWindow)
        window.user, window.hwnd, window.choose = Mock(), 1, Mock()
        window.user.VkKeyScanExW.return_value = 0xbb
        window.bound, window.bindings, window.visible = None, {}, True
        for size in range(1, 6):
            window.bind_choices(4, size)
        window.user.UnregisterHotKey.assert_not_called()
        self.assertEqual([c.args[-1] for c in window.user.RegisterHotKey.call_args_list],
                         [13, 74, 75, 76, 0xbb])
        for key in range(5):
            window._message(1, 0x312, key, 0)
            window.choose.assert_called_with(key or None)
        window.hide()
        self.assertEqual(window.user.UnregisterHotKey.call_count, 5)
        self.assertFalse(window.bindings)

    def test_hotkey_conflict_warns_once(self):
        window = PreviewWindow.__new__(PreviewWindow)
        window.user, window.hwnd = Mock(), 1
        window.user.RegisterHotKey.side_effect = lambda hwnd, i, mod, vk: bool(i)
        window.bindings, window.bound, window.warned_keys = {}, None, set()
        with self.assertLogs('kana_rewriter.preview_window', level='WARNING') as logs:
            window.bind_choices(4, 1)
            window.bind_choices(4, 2)
        self.assertEqual(len(logs.output), 1)
        self.assertIn('Alt+Enter', logs.output[0])
        self.assertNotIn(0, window.bindings)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows preview')
    def test_explicit_choice_applies_without_another_conversion_or_auto_enter(self):
        import ctypes
        from kana_rewriter import winapi as win
        from kana_rewriter.__main__ import run_windows

        def messages(pointer, *args):
            msg = ctypes.cast(pointer, ctypes.POINTER(win.W.MSG)).contents
            msg.message, msg.wParam = 0x0312, 3
            return 1

        selected = Choice(FIELD.target, FIELD.tid, 90, 'さんぽ', '朝の', '散歩に行き')
        with patch.object(win.user, 'RegisterHotKey', return_value=1), \
                patch.object(win.user, 'UnregisterHotKey'), \
                patch.object(win.user, 'PeekMessageW') as peek, \
                patch.object(win, 'MessageWaiter'), patch('builtins.print'), \
                patch('kana_rewriter.direct.Desktop'), \
                patch('kana_rewriter.auto_ime.AutoImeMonitor') as monitor, \
                patch('kana_rewriter.tsf_edit.TsfCommitEditor') as editor, \
                patch('kana_rewriter.preview.LivePreview') as preview:
            first = True

            def poll(*args):
                nonlocal first
                if first:
                    first = False
                    return 0
                return messages(*args)

            peek.side_effect = poll
            preview.return_value.take_choice.return_value = selected
            converter = Mock()
            config = Config(completion_model_path='model', hotkey_quit='Ctrl+Alt+Q')
            self.assertEqual(run_windows(converter, config, preview=True), 0)
            editor.return_value.apply_choice.assert_called_once_with(selected, 1, 64)
            monitor.return_value.take.assert_not_called()
            converter.convert_selection.assert_not_called()

    @unittest.skipUnless(sys.platform == 'win32', 'Windows preview')
    def test_only_current_display_can_be_accepted(self):
        window, connection = Mock(), Mock()
        window.user.GetForegroundWindow.return_value = 1
        connection.poll.return_value = False
        shared = {}

        def reader(config, output, stop):
            shared['output'] = output
            target = PreviewTarget('今朝の', 'さんぽ', '後', reading_text='さんぽ')
            output['value'] = (time.monotonic(), ('key', target, 10, 20, 1, (FIELD.target, 4, 1), 90))

        def run():
            poll = create.call_args.args[0]
            poll()
            generation = connection.send.call_args.args[0][0]
            connection.poll.side_effect = [True, False]
            connection.recv.return_value = (generation, '散歩')
            worker.return_value.update.return_value = ('に', '行き', 'ます', '。')
            poll()
            worker.return_value.update.assert_called_with(generation, '朝の散歩')
            window.choose(2)
            connection.send.assert_called_with(('choice', Choice(FIELD.target, 4, 90, 'さんぽ',
                                                                '朝の', '散歩に行き')))
            connection.poll.side_effect = None
            worker.return_value.update.return_value = ()
            window.show.reset_mock()
            poll()
            worker.return_value.update.assert_called_with(None)
            window.show.assert_not_called()
            connection.poll.side_effect = [True, False]
            connection.recv.return_value = ('choice_failed', None)
            poll()
            worker.return_value.update.assert_called_with(generation, '朝の散歩')
            window.show.assert_called_once_with('散歩', 10, 20, 'さんぽ')
            connection.poll.side_effect = None
            _, snapshot = shared['output']['value']
            shared['output']['value'] = (time.monotonic(), ('new', *snapshot[1:]))
            poll()
            generation = connection.send.call_args.args[0][0]
            connection.poll.side_effect = [True, False]
            connection.recv.return_value = (generation, '散歩')
            worker.return_value.update.return_value = ('に', '行き', 'ます', '。')
            poll()
            connection.poll.side_effect = None
            shared['output']['value'] = (time.monotonic(), None)
            connection.send.reset_mock()
            window.choose(1)
            connection.send.assert_not_called()
            shared['output']['value'] = (time.monotonic(), ('new', *snapshot[1:]))
            window.choose(None)
            self.assertEqual(connection.send.call_args.args[0][1].replacement, '散歩に行きます。')

        window.run.side_effect = run
        with patch.dict(sys.modules, {'comtypes': Mock()}), \
                patch('kana_rewriter.preview.threading.Thread', side_effect=lambda target, **kw: Mock(start=target)), \
                patch('kana_rewriter.completion.Predictions') as worker, \
                patch('kana_rewriter.preview_window.PreviewWindow', return_value=window) as create:
            worker.return_value.update.return_value = ()
            _preview_window(Config(completion_model_path='model', context_chars=2), connection, reader)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows preview')
    def test_disabled_prediction_keeps_conversion_preview_without_worker(self):
        window, connection = Mock(), Mock()
        window.user.GetForegroundWindow.return_value = 1
        connection.poll.return_value = False
        sentinel = Mock()
        window.choose = sentinel

        def reader(config, output, stop):
            target = PreviewTarget('前の', 'さんぽ', '後', reading_text='さんぽ')
            output['value'] = (time.monotonic(), ('key', target, 10, 20, 1, (FIELD.target, 4, 1)))

        def run():
            poll = create.call_args.args[0]
            poll()
            window.show.assert_called_once_with('', 10, 20, 'さんぽ')

        window.run.side_effect = run
        with patch.dict(sys.modules, {'comtypes': Mock()}), \
                patch('kana_rewriter.preview.threading.Thread', side_effect=lambda target, **kw: Mock(start=target)), \
                patch('kana_rewriter.completion.Predictions') as worker, \
                patch('kana_rewriter.completion.PromptWindow') as prompt_window, \
                patch('kana_rewriter.preview_window.PreviewWindow', return_value=window) as create:
            _preview_window(Config(completion_model_path='model', completion_enabled=False,
                                   context_chars=2), connection, reader)
        worker.assert_not_called()
        prompt_window.for_config.assert_not_called()
        self.assertIs(window.choose, sentinel)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows preview')
    def test_disabled_prediction_ignores_choices_and_skips_completion_context(self):
        import ctypes
        from kana_rewriter import winapi as win
        from kana_rewriter.__main__ import run_windows

        def messages(pointer, *args):
            msg = ctypes.cast(pointer, ctypes.POINTER(win.W.MSG)).contents
            msg.message, msg.wParam = 0x0312, 3
            return 1

        first = True
        def peek(pointer, *args):
            nonlocal first
            if first:
                first = False
                return 0
            return messages(pointer)

        with patch.object(win.user, 'RegisterHotKey', return_value=1), \
                patch.object(win.user, 'UnregisterHotKey'), \
                patch.object(win.user, 'PeekMessageW', side_effect=peek), \
                patch.object(win, 'MessageWaiter'), patch('builtins.print'), \
                patch('kana_rewriter.direct.Desktop'), \
                patch('kana_rewriter.auto_ime.AutoImeMonitor') as monitor, \
                patch('kana_rewriter.tsf_edit.TsfCommitEditor') as editor, \
                patch('kana_rewriter.preview.LivePreview') as preview:
            monitor.return_value.take.return_value = None
            preview.return_value.caret_source = None
            config = Config(completion_model_path='model', completion_enabled=False,
                            auto_replace_on_ime_commit=True, hotkey_quit='Ctrl+Alt+Q')
            self.assertEqual(run_windows(Mock(), config, preview=True), 0)
            preview.return_value.take_choice.assert_not_called()
            self.assertIsNone(preview.return_value.caret_source)
            editor.assert_called_once_with(config.tsf_edit_path, 0)
            editor.return_value.apply_choice.assert_not_called()

class PhraseTests(unittest.TestCase):
    def test_opt_in(self):
        self.assertFalse(Config().completion_phrases)
        with self.assertRaises(ValueError):
            Config(completion_phrases='false')

    def test_suffix_and_boundaries(self):
        from kana_rewriter.phrase_completion import continuation
        self.assertEqual(continuation('本当にありがと'), ('う', 'ございます', '。'))
        self.assertEqual(continuation('今週もよろしくお願いし'), ('ます', '。'))
        self.assertEqual(continuation('今日は駅前で'), ())
        self.assertEqual(continuation('また、資料を送付'), ('する', '。'))
        self.assertEqual(continuation('承知しました。資料を送付'), ('します', '。'))

    def test_intentional_repeat(self):
        from kana_rewriter.phrase_completion import continuation
        self.assertEqual(continuation('期待にわくわ'), ('く',))
        self.assertEqual(continuation('期待にわくわく'), ())

    def test_stream_cancellation_and_length(self):
        from kana_rewriter.completion import Rinna
        from kana_rewriter.core import ConversionCancelled
        model = Rinna.__new__(Rinna)
        model.phrases = True
        cancel = threading.Event()
        self.assertEqual(list(blocks(model.generate('どうもありがと', cancel), 2)), ['う'])
        stream = model.generate('どうもありがと', cancel)
        self.assertEqual(next(stream), 'う')
        cancel.set()
        with self.assertRaises(ConversionCancelled):
            next(stream)

    def test_third_cycle_is_discouraged_but_still_possible(self):
        from types import SimpleNamespace
        from kana_rewriter.completion import BundledTokenizer, Rinna
        try:
            import numpy as np
        except ImportError:
            self.skipTest('numpy unavailable')
        model = Rinna.__new__(Rinna)
        model.config = SimpleNamespace(n_layer=12)
        model.tokenizer = BundledTokenizer.__new__(BundledTokenizer)
        model.tokenizer.ending_bias = {}
        model.phrases = True
        scores = np.array([0., 3., 1.])
        self.assertEqual(model._next_token(scores.copy(), [0, 1, 2], 0), 1)
        self.assertEqual(model._next_token(scores.copy(), [0, 1, 2, 1, 2], 0), 2)
        self.assertEqual(model._next_token(scores * 10, [0, 1, 2, 1, 2], 0), 1)

    def test_repeat_measure_excludes_expected_pairs(self):
        from scripts.benchmark_completion import repeat_flag
        self.assertFalse(repeat_flag('昨日からどん', 'どん', 'どん増える'))
        self.assertTrue(repeat_flag('昨日からどんどん', 'どん', '増える'))

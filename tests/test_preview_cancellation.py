"""Preview preemption without desktop input or a model dependency."""
from concurrent.futures import ThreadPoolExecutor
import multiprocessing
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kana_rewriter.core import Config, Converter, ConversionCancelled
from kana_rewriter.preview import LivePreview
from kana_rewriter.text import TextRegion


def preview_fixture(converter, pool):
    preview = LivePreview.__new__(LivePreview)
    preview.converter, preview.pool = converter, pool
    preview.stop = threading.Event()
    preview.paused = threading.Event()
    preview.request_lock = threading.Lock()
    preview.cancel = None
    preview.choice = None
    preview.pause_revision = 0
    return preview


class ConversionCancellationTests(unittest.TestCase):
    def test_zenz_reuses_previews_only_with_both_contexts_matching(self):
        converter = Converter(Config(context_chars=2))
        converter.llm = Mock()
        generate = converter.llm.create_completion
        generate.return_value = {'choices': [{'text': '散歩', 'finish_reason': 'stop'}]}
        with patch.dict('sys.modules', {'llama_cpp': SimpleNamespace(StoppingCriteriaList=list)}):
            def preview(source):
                return converter.convert_selection(source, '今朝の', 'に行く', cancel=threading.Event())
            preview('さんぽ')
            preview('さんぽに')
            self.assertEqual(preview('さんぽ'), '散歩')
            self.assertEqual(converter.convert_selection('さんぽ', '朝の', 'に行'), '散歩')
            self.assertEqual(generate.call_count, 2)
            converter.convert_selection('さんぽ', '朝の', 'をする')
            converter.convert_selection('さんぽ', '夜の', 'に行')
            self.assertEqual(generate.call_count, 4)
            with self.assertRaises(ValueError):
                converter.convert_selection('さんぽ', '</s>朝の', 'に行')

    def test_recent_results_bound_and_expiration(self):
        from kana_rewriter.core import RecentResults
        cache = RecentResults()
        with patch('kana_rewriter.core.time.monotonic', return_value=0) as clock:
            for i in range(17):
                cache.put(str(i), i)
            self.assertIsNone(cache.get('0'))
            self.assertEqual(cache.get('1'), 1)
            clock.return_value = 15
            self.assertIsNone(cache.get('16'))

    def test_jinen_commit_reuses_only_the_last_matching_validated_prompt(self):
        converter = Converter(Config(model_format='jinen_v2', context_chars=2))
        converter.llm = Mock()
        generate = converter.llm.create_completion
        generate.return_value = {'choices': [{'text': '散歩', 'finish_reason': 'stop'}]}
        with patch.dict('sys.modules', {'llama_cpp': SimpleNamespace(StoppingCriteriaList=list)}):
            converter.convert_selection('さんぽ', '今日の', cancel=threading.Event())
            self.assertEqual(converter.convert_selection('さんぽ', '日の'), '散歩')
            self.assertEqual(generate.call_count, 1)
            converter.convert_selection('さんぽ', '日の')
            self.assertEqual(generate.call_count, 2)
            converter.convert_selection('さんぽ', '朝の', cancel=threading.Event())
            converter.convert_selection('さんぽ', '夜の')
            self.assertEqual(generate.call_count, 4)

    def test_cancelled_before_start_never_loads_model(self):
        converter = Converter(Config())
        cancel = threading.Event()
        cancel.set()
        with patch.object(converter, 'load_model') as load:
            with self.assertRaises(ConversionCancelled):
                converter.convert_selection('さんぽ', cancel=cancel)
        load.assert_not_called()

    def test_partial_stop_is_discarded_and_next_conversion_has_no_cancel(self):
        for model_format in ('zenz_v3_2', 'jinen_v1', 'jinen_v2', 'chat'):
            with self.subTest(model_format=model_format):
                converter = Converter(Config(model_format=model_format))
                converter.llm = Mock()
                converter.llm.tokenize.return_value = [1, 2]
                cancel = threading.Event()
                def generate(**request):
                    if 'stopping_criteria' in request:
                        check = request['stopping_criteria'][0]
                        self.assertFalse(check(None, None))
                        cancel.set()
                        self.assertTrue(check(None, None))
                    return {'choices': [{'text': '散歩', 'message': {'content': '散歩'},
                                         'finish_reason': 'stop'}]}
                converter.llm.create_completion.side_effect = generate
                converter.llm.create_chat_completion.side_effect = generate
                with patch.dict('sys.modules', {'llama_cpp': SimpleNamespace(StoppingCriteriaList=list)}):
                    with self.assertRaises(ConversionCancelled):
                        converter.convert_selection('さんぽ', cancel=cancel)
                    self.assertEqual(converter.convert_selection('さんぽ'), '散歩')
                call = (converter.llm.create_chat_completion if model_format == 'chat'
                        else converter.llm.create_completion)
                self.assertNotIn('stopping_criteria', call.call_args.kwargs)

    def test_cancel_between_spans_does_not_start_next_span(self):
        converter = Converter(Config())
        cancel = threading.Event()
        def first(*args, **kwargs):
            cancel.set()
            return '散歩'
        with patch.object(converter, 'convert', side_effect=first) as convert:
            with self.assertRaises(ConversionCancelled):
                converter.convert_selection('さんぽ、てんき', cancel=cancel)
        convert.assert_called_once()


class PreviewPreemptionTests(unittest.TestCase):
    def test_stale_work_yields_but_next_candidate_can_finish_during_typing(self):
        started, protected, release = threading.Event(), threading.Event(), threading.Event()
        def convert(source, left, right, *, cancel):
            if source == 'かくに':
                started.set()
                if not cancel.wait(2):
                    raise AssertionError('Stale inference was not cancelled')
                raise ConversionCancelled()
            if source == 'かくにん':
                protected.set()
                release.wait(2)
                return '確認'
            return '確認中'

        parent, child = multiprocessing.Pipe()
        with ThreadPoolExecutor(max_workers=1) as pool:
            preview = preview_fixture(SimpleNamespace(convert_selection=convert), pool)
            preview.stale_after = 0
            preview.connection = parent
            thread = threading.Thread(target=preview._run)
            thread.start()
            try:
                child.send((1, TextRegion('', 'かくに', '。')))
                self.assertTrue(started.wait(2))
                self.assertFalse(child.poll(.05))
                child.send((2, TextRegion('', 'かくにん', '。')))
                self.assertTrue(protected.wait(2))
                child.send((3, TextRegion('', 'かくにんちゅう', '。')))
                self.assertFalse(child.poll(.05))
                release.set()
                for expected in [(2, '確認'), (3, '確認中')]:
                    self.assertTrue(child.poll(2))
                    self.assertEqual(child.recv(), expected)
            finally:
                release.set()
                preview.pause()
                preview.stop.set()
                thread.join(timeout=3)
                parent.close()
                child.close()

    def test_running_preview_yields_to_commit_and_resumes_with_fresh_token(self):
        started = threading.Event()
        tokens = []
        order = []
        def convert(source, left, right, *, cancel):
            tokens.append(cancel)
            if len(tokens) == 1:
                started.set()
                if not cancel.wait(3):
                    raise AssertionError('Preview never received cancellation')
                order.append('cancelled')
                raise ConversionCancelled()
            self.assertFalse(cancel.is_set())
            order.append('new-preview')
            return '散歩'
        converter = Mock()
        converter.convert_selection.side_effect = convert
        parent, child = multiprocessing.Pipe()
        with ThreadPoolExecutor(max_workers=1) as pool:
            preview = preview_fixture(converter, pool)
            preview.connection = parent
            thread = threading.Thread(target=preview._run)
            thread.start()
            try:
                region = TextRegion('', 'さんぽ', '')
                child.send((1, region))
                self.assertTrue(started.wait(3))
                preview.pause()
                commit = pool.submit(lambda: order.append('commit'))
                commit.result(timeout=3)
                self.assertFalse(child.poll(.05))
                self.assertEqual(order, ['cancelled', 'commit'])
                preview.resume()
                self.assertTrue(child.poll(3))
                self.assertEqual(child.recv(), ('refresh', 1))
                child.send((1, region))
                self.assertTrue(child.poll(3))
                self.assertEqual(child.recv(), (1, '散歩'))
                self.assertIsNot(tokens[0], tokens[1])
                self.assertEqual(order, ['cancelled', 'commit', 'new-preview'])
            finally:
                preview.pause()
                preview.stop.set()
                thread.join(timeout=3)
                parent.close()
                child.close()
            self.assertFalse(thread.is_alive())

    def test_queued_preview_is_skipped_before_commit(self):
        release = threading.Event()
        submitted = threading.Event()
        converter = Mock()
        parent, child = multiprocessing.Pipe()
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(release.wait, 3)
            preview = preview_fixture(converter, pool)
            preview.connection = parent
            submit = pool.submit
            def record(*args, **kwargs):
                future = submit(*args, **kwargs)
                if args[0] == preview._convert:
                    submitted.set()
                return future
            with patch.object(pool, 'submit', side_effect=record):
                thread = threading.Thread(target=preview._run)
                thread.start()
                try:
                    child.send((1, TextRegion('', 'さんぽ', '')))
                    self.assertTrue(submitted.wait(3))
                    preview.pause()
                    commit = pool.submit(lambda: 'commit')
                    release.set()
                    self.assertEqual(commit.result(timeout=3), 'commit')
                    converter.convert_selection.assert_not_called()
                    self.assertFalse(child.poll(.05))
                finally:
                    release.set()
                    preview.stop.set()
                    thread.join(timeout=3)
                    parent.close()
                    child.close()
            self.assertFalse(thread.is_alive())

    def test_pause_discards_completed_result_before_publication(self):
        preview = preview_fixture(Mock(), Mock())
        preview.connection = Mock()
        preview.stop = Mock()
        preview.stop.is_set.side_effect = [False, False, True]
        preview.connection.poll.side_effect = [True, False, False]
        preview.connection.recv.return_value = (1, TextRegion('', 'さんぽ', ''))
        future = Mock()
        def completed():
            preview.pause()
            preview.resume()
            return True
        future.done.side_effect = completed
        future.result.return_value = '散歩'
        preview.pool.submit.return_value = future
        preview._run()
        preview.connection.send.assert_called_once_with(('refresh', 1))

    def test_paused_request_is_not_submitted_and_is_refreshed_after_resume(self):
        preview = preview_fixture(Mock(), Mock())
        preview.connection = Mock()
        preview.stop = Mock()
        def wait_steps():
            yield False
            preview.resume()
            yield False
            yield True
        preview.stop.is_set.side_effect = wait_steps()
        preview.connection.poll.side_effect = [True, False, False]
        preview.connection.recv.return_value = (1, TextRegion('', 'さんぽ', ''))
        preview.pause()
        preview._run()
        preview.pool.submit.assert_not_called()
        preview.connection.send.assert_called_once_with(('refresh', 1))

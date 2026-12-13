import unittest
from unittest.mock import Mock

from kana_rewriter.core import Config, Converter, Capture, apply_result
from kana_rewriter.text import TextRegion, split_at_caret, zenz_prompt, jinen_prompt, katakana_reading


class ZenzTests(unittest.TestCase):
    def test_onnx_cache_excludes_deleted_tokens_and_handles_context_changes(self):
        try:
            import numpy as np
            from kana_rewriter.zenz_onnx import ZenzOnnx
        except ModuleNotFoundError as exc:
            self.skipTest(str(exc))
        model = ZenzOnnx.__new__(ZenzOnnx)
        model.eos = 3
        model.tokenizer = Mock()
        model.tokenizer.encode.side_effect = lambda text, **kw: Mock(ids=list(map(ord, text)))
        model.tokenizer.decode.return_value = "確認"
        calls = []

        def run(_, feed):
            past = feed["past0"].flatten().tolist()
            ids = feed["ids"][0].tolist()
            self.assertEqual(feed["positions"][0, 0], len(past))
            calls.append(("".join(map(chr, past)), "".join(map(chr, ids))))
            layer = np.array(past + ids).reshape(1, 1, 1, -1, 1)
            return [np.eye(4)[[3]], *([layer] * 6)]

        model.session = Mock()
        model.session.run.side_effect = run
        model.kv_mode = "prefix"
        for prompt in ("abcX", "abcd", "abc", "abc"):
            model.complete(prompt, 1, None)
        self.assertEqual(calls, [("", "abcX"), ("abc", "d"), ("ab", "c"), ("ab", "c")])
        calls.clear()
        model.kv_mode = "context"
        model._previous = None
        for prompt in ("ab\uee00X", "ab\uee00Y", "ac\uee00Y"):
            model.complete(prompt, 1, None)
        self.assertEqual(calls, [("", "ab"), ("ab", "\uee00X"), ("ab", "\uee00Y"),
                                 ("", "ac"), ("ac", "\uee00Y")])

    def test_onnx_rejects_control_output_and_passes_both_contexts(self):
        client = Converter(Config(model_path='model.onnx', context_chars=2))
        client.llm = Mock()
        client.llm.complete.return_value = {
            'choices': [{'text': '当機\uee08', 'finish_reason': 'stop'}]}
        with self.assertRaises(ValueError):
            client.convert('とうき', 'あいう', 'かきく')
        client.llm.complete.assert_called_once_with(
            zenz_prompt('とうき', 'いう', 'かき'), client.config.max_tokens, None)

    def test_onnx_eos_limit_and_cancel_never_reuse_partial_output(self):
        import threading
        from kana_rewriter.core import ConversionCancelled
        try:
            import numpy as np
            from kana_rewriter.zenz_onnx import ZenzOnnx
        except ModuleNotFoundError as exc:
            self.skipTest(str(exc))
        model = ZenzOnnx.__new__(ZenzOnnx)
        model.eos = 3
        model.tokenizer = Mock()
        model.tokenizer.encode.return_value.ids = [8, 9]
        model.tokenizer.decode.return_value = '確認'
        model.session = Mock()
        cancel = threading.Event()

        def run(_, feed):
            if feed['positions'][0, 0] == 0:
                self.assertEqual(feed['past0'].shape[3], 0)
                return [np.eye(6)[[5]], *range(6)]
            self.assertEqual(feed['ids'].tolist(), [[5]])
            self.assertEqual(feed['positions'].tolist(), [[2]])
            return [np.eye(6)[[3]], *range(6)]

        model.session.run.side_effect = run
        cancel.set()
        with self.assertRaises(ConversionCancelled):
            model.complete('test', 3, cancel)
        model.session.run.assert_not_called()
        cancel.clear()
        with self.assertRaises(ValueError):
            model.complete('test', 1, cancel)
        self.assertEqual(model.complete('test', 2, cancel)['choices'][0]['text'], '確認')
        model.tokenizer.decode.assert_called_once_with([5], skip_special_tokens=False)

    def test_split_target_left_and_right(self):
        line = "歯が痛いので、はいしゃに行く"
        caret = len("歯が痛いので、はいしゃ")
        region = split_at_caret(line, caret)
        self.assertEqual(region, TextRegion("歯が痛", "いので、はいしゃ", "に行く"))
        self.assertEqual(region.rebuild("いので、歯医者"), "歯が痛いので、歯医者に行く")

    def test_scan_stops_at_boundaries(self):
        for boundary in ("。", "漢", "𠮷", "々", "カ", "ｶ", "ヽ", "ヾ", "ㇰ", "\n"):
            line = "まえ" + boundary + "きょう"
            self.assertEqual(split_at_caret(line, len(line)).target, "きょう")

    def test_shared_kana_marks_follow_preceding_script(self):
        for word in ('ぷれびゅー', 'こーひー', 'か\u3099', 'は\u309a', 'ぷれびゅーー'):
            self.assertEqual(split_at_caret(word, len(word)).target, word)
        for word in ('コーヒー', 'カ\u3099', 'プレビュー'):
            with self.assertRaises(ValueError):
                split_at_caret(word, len(word))

    def test_default_boundary_preserves_other_characters(self):
        for middle in ("、", "?", "!", " ", "A"):
            line = "前。まえ" + middle + "きょう"
            self.assertEqual(split_at_caret(line, len(line)).target, "まえ" + middle + "きょう")

    def test_katakana_stays_in_left_context(self):
        for word in ("コーヒー", "ｺｰﾋｰ", "カ\u3099"):
            line = "まえ" + word + "をのむ。"
            region = split_at_caret(line, len(line))
            self.assertEqual(region, TextRegion("まえ" + word, "をのむ", "。"))
            self.assertEqual(region.rebuild("を飲む"), "まえ" + word + "を飲む。")

    def test_katakana_at_caret_has_no_target(self):
        for line in ("コーヒー", "まえカ。", "ｺｰﾋｰ"):
            with self.assertRaises(ValueError):
                split_at_caret(line, len(line))

    def test_configured_boundaries_and_trailing_characters_are_independent(self):
        line = "前。まえ、きょう?"
        self.assertEqual(split_at_caret(line, len(line)), TextRegion("前。", "まえ、きょう", "?"))
        self.assertEqual(split_at_caret(line, len(line), conversion_delimiters="。、"),
                         TextRegion("前。まえ、", "きょう", "?"))
        self.assertEqual(split_at_caret(line, len(line), trailing_punctuation="。"),
                         TextRegion("前。", "まえ、きょう?", ""))
        self.assertEqual(split_at_caret("前きょう", 4, stop_at_kanji=False),
                         TextRegion("", "前きょう", ""))

    def test_simple_rule_includes_particles(self):
        self.assertEqual(split_at_caret("私はきょう", 5), TextRegion("私", "はきょう", ""))

    def test_no_hiragana_at_caret(self):
        for line, caret in (("今日", 2), ("今日。", 3), ("？！", 2), ("。", 1), ("", 0), ("きょう", 0)):
            with self.assertRaises(ValueError):
                split_at_caret(line, caret)

    def test_trailing_punctuation_is_retained(self):
        for punctuation in ("。", "、", "？", "?", "！", "!", ",", ".", "，", "．", "?!", "。。"):
            with self.subTest(punctuation=punctuation):
                text = "前。きょう" + punctuation + "後"
                region = split_at_caret(text, len(text) - 1)
                self.assertEqual(region, TextRegion("前。", "きょう", punctuation + "後"))
                self.assertEqual(region.rebuild("今日"), "前。今日" + punctuation + "後")

    def test_sentence_final_period_is_preserved_and_scan_stops_at_boundary(self):
        for left in ("まえ。", "漢"):
            with self.subTest(left=left):
                line = left + "さんぽでもしようか。後ろ"
                caret = len(left + "さんぽでもしようか。")
                region = split_at_caret(line, caret)
                self.assertEqual(region, TextRegion(left, "さんぽでもしようか", "。後ろ"))
                self.assertEqual(region.rebuild("散歩でもしようか"), left + "散歩でもしようか。後ろ")

    def test_sentence_final_period_at_end_of_line(self):
        line = "今日はいい天気だ。さんぽでもしようか。"
        region = split_at_caret(line, len(line))
        self.assertEqual(region, TextRegion("今日はいい天気だ。", "さんぽでもしようか", "。"))
        self.assertEqual(region.rebuild("散歩でもしようか"), "今日はいい天気だ。散歩でもしようか。")

    def test_caret_bounds(self):
        for caret in (-1, 10):
            with self.assertRaises(ValueError):
                split_at_caret("あ", caret)

    def test_exact_v32_protocol(self):
        self.assertEqual(zenz_prompt("はいしゃ", "歯が痛いので、", "に行く"),
                         "\uee02歯が痛いので、\uee07に行く\uee00ハイシャ\uee01")
        self.assertEqual(zenz_prompt("きょう"), "\uee00キョウ\uee01")
        self.assertEqual(zenz_prompt("あ", right="後"), "\uee07後\uee00ア\uee01")

    def test_context_is_trimmed_nearest_to_target(self):
        self.assertEqual(zenz_prompt("あ", "012345", "abcdef", 3),
                         "\uee02345\uee07abc\uee00ア\uee01")
        self.assertEqual(zenz_prompt("あ", "左", "右", 0), "\uee00ア\uee01")

    def test_normalize_reading_without_normalizing_context(self):
        self.assertEqual(katakana_reading("か\u3099っこうヴァーゝゞ"), "ガッコウヴァーヽヾ")
        self.assertIn("Ａ", zenz_prompt("あ", "Ａ"))

    def test_reject_nonreading(self):
        for reading in ("今日", "きょう。", "きょう です", "ｷｮｳ", ""):
            with self.assertRaises(ValueError):
                katakana_reading(reading)

    def test_reject_protocol_tokens_in_context(self):
        for marker in ("\uee00", "\uee01", "\uee02", "\uee07", "</s>"):
            with self.assertRaises(ValueError):
                zenz_prompt("あ", left=marker)

    def test_raw_completion_and_no_chat_template(self):
        client = Converter(Config(model_format="zenz_v3_2"))
        client.llm = Mock()
        client.llm.tokenize.return_value = [100, 101, 102]
        client.llm.create_completion.return_value = {
            "choices": [{"text": "歯医者", "finish_reason": "stop"}]}
        self.assertEqual(client.convert("はいしゃ", "歯が痛いので、", "に行く"), "歯医者")
        client.llm.tokenize.assert_called_once_with(
            "\uee02歯が痛いので、\uee07に行く\uee00ハイシャ\uee01".encode("utf-8"),
            add_bos=False, special=True)
        args = client.llm.create_completion.call_args.kwargs
        self.assertEqual(args["prompt"], [100, 101, 102])
        self.assertEqual(args["temperature"], 0)
        self.assertEqual(args["repeat_penalty"], 1.0)
        self.assertEqual(args["stop"], ["</s>"])
        client.llm.create_chat_completion.assert_not_called()

    def test_jinen_left_only_protocol(self):
        self.assertEqual(jinen_prompt("はいしゃ", "歯が痛いので、"),
                         "\uee02歯が痛いので、\uee00ハイシャ\uee01")
        self.assertEqual(jinen_prompt("きょう"), "\uee02\uee00キョウ\uee01")
        client = Converter(Config(model_format="jinen_v1"))
        client.llm = Mock()
        client.llm.create_completion.return_value = {
            "choices": [{"text": "歯医者", "finish_reason": "stop"}]}
        self.assertEqual(client.convert("はいしゃ", "歯が痛いので、", "右文脈"), "歯医者")
        actual = client.llm.tokenize.call_args.args[0].decode("utf-8")
        self.assertEqual(actual, "\uee02歯が痛いので、\uee00ハイシャ\uee01")
        self.assertNotIn("\uee07", actual)

    def test_completion_rejects_truncation_and_markers(self):
        client = Converter(Config())
        client.llm = Mock()
        for text, reason in (("歯医者", "length"), ("\uee02歯医者", "stop"),
                             ("歯医者\n", "stop"), ("歯 医者", "stop")):
            client.llm.create_completion.return_value = {
                "choices": [{"text": text, "finish_reason": reason}]}
            with self.assertRaises(ValueError):
                client.convert("はいしゃ")

    def test_replacement_preserves_original_context_not_trimmed_prompt(self):
        from kana_rewriter.editor import replacement_plan
        desktop = Mock()
        region = TextRegion("長い文脈。歯が痛いので、", "はいしゃ", "に行く。後ろの文")
        original = region.rebuild(region.target)
        capture = Capture(original, ("window", 1, 2), region,
                          len(region.left + region.target), edit_token=1)
        desktop.apply.return_value = True
        self.assertEqual(capture.source, "はいしゃ")
        self.assertTrue(apply_result(desktop, capture, "歯医者"))
        desktop.apply.assert_called_once_with(capture, "歯医者")
        self.assertEqual(replacement_plan(capture, "歯医者"),
                         (len(region.left), len(region.left + region.target),
                          region.rebuild("歯医者"), len(region.left + "歯医者")))

    def test_region_no_change_does_not_reinsert_line(self):
        desktop = Mock()
        region = TextRegion("前", "です", "後")
        capture = Capture(region.rebuild(region.target), None, region)
        self.assertFalse(apply_result(desktop, capture, "です"))
        self.assertEqual(desktop.mock_calls, [])

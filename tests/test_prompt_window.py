import unittest
from kana_rewriter.completion import PromptWindow, PredictionCancel
from kana_rewriter.core import Config, ConversionCancelled


class PromptWindowTests(unittest.TestCase):
    def test_consecutive_add_delete_and_move(self):
        s = ''.join(chr(0x3041+i) for i in range(96))
        w = PromptWindow()
        for end in range(80,89):
            self.assertEqual(w.select(1,s[end-80:end]),s[56:end])
        self.assertEqual(w.select(1,s[:87]), s[56:87])
        self.assertEqual(w.select(2,s[:87]), s[63:87])
        self.assertEqual(w.select(2,s[:31]), s[7:31])
        self.assertEqual(w.select(2,''),'')
        self.assertEqual(w.select(2,'短文'),'短文')

    def test_rollover_and_rewrite(self):
        w = PromptWindow()
        s = ''.join(chr(0x4e00+i) for i in range(96))
        for end in range(80,90):
            text=s[:end]
            window=w.select(1,text)
            self.assertTrue(text.endswith(window))
            self.assertEqual(len(window),24+(end-80)%9)
        self.assertEqual(w.select(1,s[:88]+'書'),s[65:88]+'書')
        self.assertFalse(Config().completion_adaptive_context)

    def test_cancel_during_onnx_does_not_affect_next_run(self):
        import numpy as np
        from kana_rewriter.qwen_onnx import QwenOnnx
        from unittest.mock import Mock
        model=QwenOnnx.__new__(QwenOnnx)
        model.emb=np.zeros((1,840),dtype=np.uint8)
        model.cos=model.sin=model.mask=np.zeros((1,1))
        model.keys=[]
        model.session=Mock()
        first=PredictionCancel()
        def abort(_,feed,opts):
            first.set()
            self.assertTrue(opts.terminate)
            raise RuntimeError('terminated')
        model.session.run.side_effect=abort
        with self.assertRaises(ConversionCancelled):
            model.step([0],0,[],first)
        self.assertIsNone(first.run_options)
        model.session.run.side_effect=None
        model.session.run.return_value=([[1]],)
        self.assertEqual(model.step([0],0,[],PredictionCancel()),([1],[]))
        self.assertFalse(model.session.run.call_args.args[2].terminate)

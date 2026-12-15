import unittest
from unittest.mock import Mock, patch
from kana_rewriter.gguf_completion import PromptStates


class StateTests(unittest.TestCase):
    def setUp(self):
        self.cache = PromptStates()
        self.llm = Mock(input_ids=[0]*10)
        self.api = Mock()
        self.api.llama_state_seq_get_size.return_value = 4
        self.api.llama_state_seq_get_data.return_value = 4
        self.api.llama_state_seq_set_data.return_value = 4
        context = patch.dict('sys.modules', llama_cpp=self.api)
        context.start()
        self.addCleanup(context.stop)

    def test_longest_prefix_and_edits(self):
        for ids, suffix in [
            ([1,2],[1,2]), ([1,2,3],[3]), ([1,2,3,4],[4]),
            ([1,2,5],[5]), ([1,9],[1,9]), ([1,9],[1,9]),
        ]:
            self.cache.evaluate(self.llm, ids)
            self.llm.eval.assert_called_with(suffix)
        self.assertEqual(len(self.cache.entries), 4)

    def test_failed_restore_recomputes_all(self):
        self.cache.evaluate(self.llm, [1,2])
        self.api.llama_state_seq_set_data.return_value = 0
        self.cache.evaluate(self.llm, [1,2,3])
        self.llm.eval.assert_called_with([1,2,3])
        self.assertEqual(len(self.cache.entries), 1)

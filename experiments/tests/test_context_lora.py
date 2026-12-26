import unittest

from scripts.train_context_lora import mixed, samples


class ContextDataTest(unittest.TestCase):
    def test_mixed_replay_ratio(self):
        short = [(str(i),'です。') for i in range(100)]
        pool = ['今日はお昼から外出の予定があります。'*5]
        rows = list(mixed(pool,short,800))
        self.assertEqual(len(rows),800)
        self.assertEqual(sum(row in short for row in rows),320)
        self.assertTrue(all(a and b for a,b in rows))

    def test_matched_examples(self):
        pool = ['あいうえお'*15+'。','かきくけこ'*18+'。']
        runs = {m:list(samples(m,pool,32)) for m in 'BCDE'}
        for i in range(32):
            if i%4:
                self.assertEqual(runs['B'][i],runs['C'][i])
            if i%8 not in (1,2,3):
                self.assertEqual(runs['C'][i],runs['D'][i])
            if i%8!=7:
                self.assertEqual(runs['D'][i],runs['E'][i])
        for a,b in runs['C'][::4]:
            self.assertIn(a[-1]+b[:-1],a[:-1])
        for offset in range(1,32,8):
            for i in (offset,offset+1):
                a,b = runs['D'][i]
                self.assertEqual(a+b[:2],runs['D'][i+1][0])

    def test_reproducible(self):
        pool = ['ここから長い文章を始めます。'*6]
        for m in 'BCDE':
            self.assertEqual(list(samples(m,pool,64)),list(samples(m,pool,64)))

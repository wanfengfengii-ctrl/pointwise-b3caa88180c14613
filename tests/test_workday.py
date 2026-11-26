import unittest
from tempfile import TemporaryDirectory

from demo import run_workday


class WorkdayTests(unittest.TestCase):
    def test_complete_workday(self):
        with TemporaryDirectory(prefix='huaili-workday-') as directory:
            result = run_workday(directory)
        self.assertEqual(result['originals'], result['redeemed'])
        first, silence, second, retry = (result[k] for k in ('first', 'silence', 'second', 'replay'))
        self.assertEqual([reply['played_seconds'] for reply in (first, silence, second, retry)], [1, 1, 2, 2])
        self.assertEqual([reply['sequence'] for reply in (first, silence, second, retry)], [1, None, 2, 1])
        redeemed = result['redeemed']
        self.assertEqual(redeemed['lower-first']['limit_seconds'], 5)
        total = redeemed['total']['artifact']
        self.assertEqual(total['played_seconds'], 5)
        self.assertEqual([(r['round_id'], r['played_seconds'], [t['tick_id'] for t in r['ticks']])
                          for r in total['rounds']],
                         [('old-street', 2, ['P20', 'P10']), ('river', 3, ['R3', 'R1', 'R2'])])

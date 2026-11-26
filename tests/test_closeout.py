from program.seed import load_sample_agenda
from tests.support import HttpCase


class CloseoutTests(HttpCase):
    def prepare_two_rounds(self):
        turn = self.open_and_start()
        self.tick(turn, 'P20')
        self.tick(turn, 'S1', sound=False)
        self.tick(turn, 'P10')
        self.stop(turn)
        self.open_round('river', 'open-river')
        other = self.start('river', 'mic-river')['turn_id']
        for tick_id in ('Q3', 'Q1', 'Q2'):
            self.tick(other, tick_id, round_id='river')
        self.stop(other, 'river', 'stop-river')

    def test_close_before_stop(self):
        turn = self.open_and_start()
        self.tick(turn, 'P1')
        waiting = self.closeout('clip-first', 'old-street', 202)
        self.assertEqual(waiting, {'status': 'waiting', 'request_id': 'clip-first'})
        self.assertEqual(self.get('clip-first', 202), waiting)
        self.assertEqual(self.tick(turn, 'P2')['sequence'], 2)
        self.stop(turn)
        done = self.closeout('clip-first', 'old-street')
        self.assertEqual(done['artifact']['played_seconds'], 2)
        self.assertEqual([t['tick_id'] for t in done['artifact']['ticks']], ['P1', 'P2'])
        self.assertEqual(self.get('clip-first'), done)
        self.assertEqual(self.start(request_id='restart-after-close', code=409)['reason'], 'round_no_longer_current')

    def test_zero_sound_excerpt(self):
        self.open_round()
        self.closeout('clip-first', 'old-street', 202)
        turn = self.start()['turn_id']
        self.tick(turn, 'S1', sound=False)
        stopped = self.stop(turn)
        self.restart()
        self.assertEqual(self.get('stop-1'), stopped)
        result = self.closeout('clip-first', 'old-street')
        self.assertEqual(result['artifact']['played_seconds'], 0)
        self.assertEqual(result['artifact']['ticks'], [])

    def test_reopen_final_excerpts(self):
        self.prepare_two_rounds()
        first = self.closeout('clip-first', 'old-street')
        second = self.closeout('clip-second', 'river')
        total = self.closeout('total')
        self.assertEqual((first['artifact']['played_seconds'], second['artifact']['played_seconds']), (2, 3))
        self.assertEqual(total['artifact']['played_seconds'], 5)
        self.assertEqual(total['artifact']['rounds'], [first['artifact'], second['artifact']])
        self.restart()
        self.assertEqual(self.get('total'), total)
        self.assertEqual(self.get('clip-first'), first)
        self.assertEqual(self.get('clip-second'), second)
        self.assertEqual(self.closeout('clip-first', 'old-street'), first)
        self.assertEqual(self.closeout('clip-first', 'river', 409)['reason'], 'request_conflict')

    def test_total_waits_for_all_and_keeps_program_order(self):
        self.prepare_two_rounds()
        second = self.closeout('clip-second', 'river')
        waiting = self.closeout('total', code=202)
        self.assertEqual(waiting, {'status': 'waiting', 'request_id': 'total'})
        self.assertEqual(self.get('total', 202), waiting)
        first = self.closeout('clip-first', 'old-street')
        result = self.closeout('total')
        self.assertEqual(result['artifact']['rounds'], [first['artifact'], second['artifact']])
        self.assertEqual(result['artifact']['played_seconds'], 5)

    def test_sequence_not_tick_id(self):
        self.prepare_two_rounds()
        first = self.closeout('clip-first', 'old-street')
        second = self.closeout('clip-second', 'river')
        self.assertEqual([(t['sequence'], t['tick_id']) for t in first['artifact']['ticks']], [(1, 'P20'), (2, 'P10')])
        self.assertEqual([(t['sequence'], t['tick_id']) for t in second['artifact']['ticks']],
                         [(1, 'Q3'), (2, 'Q1'), (3, 'Q2')])
        total = self.closeout('total')
        self.restart()
        self.assertEqual(self.get('clip-first')['artifact'], first['artifact'])
        self.assertEqual(self.get('total')['artifact']['rounds'], total['artifact']['rounds'])

    def test_historical_scope(self):
        self.prepare_two_rounds()
        first = self.closeout('clip-first', 'old-street')
        second = self.closeout('clip-second', 'river')
        total = self.closeout('total')
        agenda = load_sample_agenda()
        self.post('/agenda', **agenda)
        agenda['rounds'].append({'round_id': 'late', 'title': '加讲', 'initial_limit_seconds': 1})
        self.assertEqual(self.post('/agenda', 409, **agenda)['reason'], 'program_closed')
        self.restart()
        for request_id, original, kind, artifact_id in (
            ('total', total, 'program', 'huaili'), ('clip-first', first, 'round', 'old-street'),
            ('clip-second', second, 'round', 'river'),
        ):
            reopened = self.get(request_id)
            self.assertEqual(reopened, original)
            self.assertEqual(reopened['receipt']['artifact_ref'], {'kind': kind, 'id': artifact_id})

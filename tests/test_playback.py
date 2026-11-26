from program.seed import load_sample_agenda
from tests.support import HttpCase


class PlaybackTests(HttpCase):
    def test_sound_silence_and_retry(self):
        turn = self.open_and_start()
        sound = self.tick(turn, 'P20')
        self.assertEqual((sound['status'], sound['sequence'], sound['played_seconds']), ('played', 1, 1))
        silent = self.tick(turn, 'S1', sound=False)
        self.assertEqual((silent['status'], silent['sequence'], silent['played_seconds']), ('silence', None, 1))
        self.assertEqual(self.tick(turn, 'P20'), sound)
        conflict = self.tick(turn, 'P20', sound=False, code=409)
        self.assertEqual(conflict['reason'], 'tick_conflict')
        self.assertEqual(self.tick(turn, 'P20'), sound)
        self.post('/ticks', 400, round_id='old-street', turn_id=turn, tick_id='missing-sound')

    def test_silence_keeps_budget(self):
        agenda = load_sample_agenda()
        agenda['rounds'][0]['initial_limit_seconds'] = 2
        self.post('/agenda', **agenda)
        turn = self.open_and_start()
        self.assertEqual(self.tick(turn, 'P20')['played_seconds'], 1)
        self.assertEqual(self.tick(turn, 'S1', sound=False)['played_seconds'], 1)
        self.assertEqual(self.tick(turn, 'P20')['sequence'], 1)
        last = self.tick(turn, 'P10')
        self.assertEqual((last['sequence'], last['played_seconds']), (2, 2))
        self.assertEqual(self.tick(turn, 'P30', code=409)['reason'], 'limit_reached')

    def test_old_turn_tick(self):
        first = self.open_and_start()
        self.tick(first, 'P1')
        stop = self.stop(first)
        second = self.start(request_id='mic-2')['turn_id']
        self.assertNotEqual(first, second)
        self.assertEqual(self.stop(first), stop)
        self.assertEqual(self.tick(first, 'P1', code=409)['reason'], 'turn_not_current')
        self.assertEqual(self.tick(second, 'P2')['sequence'], 2)

    def test_old_turn_new_tick(self):
        first = self.open_and_start()
        self.tick(first, 'P8')
        self.stop(first)
        second = self.start(request_id='mic-2')['turn_id']
        self.assertEqual(self.tick(first, 'P9', code=409)['reason'], 'turn_not_current')
        result = self.tick(second, 'P10')
        self.assertEqual((result['turn_id'], result['sequence'], result['played_seconds']), (second, 2, 2))

    def test_reused_tick_id_new_turn(self):
        first = self.open_and_start()
        self.assertEqual(self.tick(first, 'P7')['sequence'], 1)
        self.stop(first)
        second = self.start(request_id='mic-2')['turn_id']
        result = self.tick(second, 'P7')
        self.assertEqual((result['turn_id'], result['sequence'], result['played_seconds']), (second, 2, 2))
        self.assertEqual(self.tick(second, 'P7'), result)
        self.stop(second, request_id='stop-2')
        excerpt = self.closeout('clip', 'old-street')['artifact']
        self.assertEqual([(t['turn_id'], t['tick_id']) for t in excerpt['ticks']], [(first, 'P7'), (second, 'P7')])

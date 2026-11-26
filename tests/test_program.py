from program.seed import load_sample_agenda
from tests.support import HttpCase


class AgendaTests(HttpCase):
    def test_seed_and_open(self):
        self.restart()
        agenda = self.post('/agenda', **load_sample_agenda())
        self.assertEqual([(r['round_id'], r['position'], r['initial_limit_seconds']) for r in agenda['rounds']],
                         [('old-street', 1, 8), ('river', 2, 8)])
        opened = self.open_round()
        self.assertEqual(opened['round']['initial_limit_seconds'], 8)
        self.assertTrue(opened['round']['opened'])
        self.assertEqual(self.get('open-1'), opened)
        started = self.start()
        self.assertEqual((started['turn_id'], started['round_id']), ('mic-1', 'old-street'))
        self.assertEqual(self.start(), started)

    def test_skip_unfinished_round(self):
        reply = self.open_round('river', 'skip', 409)
        self.assertEqual(reply['blocking_round_id'], 'old-street')
        self.assertEqual(self.start('river', 'not-open', 409)['reason'], 'round_not_open')
        self.assertEqual(self.get('skip', 409), reply)
        self.assertEqual(self.get('missing', 404)['status'], 'not_found')

    def test_previous_open_without_stop(self):
        self.open_round()
        self.assertEqual(self.open_round('river', 'skip-before-mic', 409)['reason'], 'predecessor_unfinished')
        turn = self.start()['turn_id']
        self.assertEqual(self.open_round('river', 'skip-active', 409)['reason'], 'predecessor_unfinished')
        self.assertEqual(self.start('river', 'mic-river-early', 409)['reason'], 'round_not_open')
        self.assertEqual(self.tick(turn, 'P1')['sequence'], 1)
        self.stop(turn)
        self.open_round('river', 'open-river')
        self.assertEqual(self.start(request_id='restart-first', code=409)['reason'], 'round_no_longer_current')

    def test_invalid_agenda(self):
        base = load_sample_agenda()
        duplicate = load_sample_agenda()
        duplicate['rounds'][1]['round_id'] = 'old-street'
        self.assertEqual(self.post('/agenda', 400, **duplicate)['status'], 'invalid')
        for value in (True, 0, -3, 1.5, None, 2**63):
            with self.subTest(value=value):
                invalid = load_sample_agenda()
                invalid['rounds'][1]['initial_limit_seconds'] = value
                self.post('/agenda', 400, **invalid)
        self.open_round()
        reversed_agenda = {**base, 'rounds': list(reversed(base['rounds']))}
        self.assertEqual(self.post('/agenda', 409, **reversed_agenda)['reason'], 'opened_round_fixed')
        edited = load_sample_agenda()
        edited['rounds'][0]['title'] = '改动已开轮'
        self.assertEqual(self.post('/agenda', 409, **edited)['reason'], 'opened_round_fixed')
        final = self.post('/agenda', **base)
        self.assertEqual([row['title'] for row in final['rounds']], ['老街开铺', '河埠记忆'])

    def test_reload_seed_after_edit(self):
        agenda = load_sample_agenda()
        agenda['rounds'][1]['initial_limit_seconds'] = 7
        self.post('/agenda', **agenda)
        opened = self.open_round()
        turn = self.start()['turn_id']
        self.stop(turn)
        self.restart()
        self.assertEqual(self.get('open-1'), opened)
        opened_second = self.open_round('river', 'open-river')
        self.assertEqual(opened_second['round']['initial_limit_seconds'], 7)
        self.assertEqual(len(self.post('/agenda', **agenda)['rounds']), 2)

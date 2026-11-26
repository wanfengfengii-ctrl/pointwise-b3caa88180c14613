from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from tests.support import HeldDelivery, HttpCase


class LimitTests(HttpCase):
    @contextmanager
    def hold_lower(self, gate, response_code):
        self.restart(gate)
        turn = self.open_and_start()
        self.play_numbered(turn, 4)
        with ThreadPoolExecutor(max_workers=1) as executor:
            response = executor.submit(self.lower, code=response_code)
            try:
                self.assertTrue(gate.entered.wait(5), 'lowering did not reach the delivery fixture')
                yield turn, response
            finally:
                gate.release.set()

    def assert_excerpt(self, round_id, request_id, tick_ids):
        artifact = self.closeout(request_id, round_id)['artifact']
        self.assertEqual(artifact['played_seconds'], len(tick_ids))
        self.assertEqual([t['tick_id'] for t in artifact['ticks']], tick_ids)
        self.assertEqual([t['sequence'] for t in artifact['ticks']], list(range(1, len(tick_ids) + 1)))

    def test_exact_ceiling(self):
        turn = self.open_and_start()
        self.play_numbered(turn, 4)
        lower = self.lower()
        self.assertEqual((lower['limit_seconds'], lower['played_seconds']), (5, 4))
        self.assertEqual(self.get('L1'), lower)
        self.assertEqual(self.tick(turn, 'P5')['sequence'], 5)
        blocked = self.tick(turn, 'P6', code=409)
        self.assertEqual((blocked['reason'], blocked['sequence'], blocked['played_seconds']), ('limit_reached', None, 5))
        self.assertEqual(self.tick(turn, 'P6', code=409), blocked)
        self.stop(turn)
        next_turn = self.start(request_id='mic-2')['turn_id']
        self.assertEqual(self.tick(next_turn, 'P7', code=409)['reason'], 'limit_reached')

    def test_lower_below_spent(self):
        turn = self.open_and_start()
        self.play_numbered(turn, 6)
        result = self.lower(code=409)
        self.assertEqual((result['reason'], result['limit_seconds'], result['played_seconds']), ('already_played', 8, 6))
        self.assertEqual(self.lower(code=409), result)
        self.assertEqual(self.get('L1', 409), result)
        self.assertEqual(self.tick(turn, 'P7')['sequence'], 7)

    def test_conflicting_request(self):
        turn = self.open_and_start()
        self.play_numbered(turn, 4)
        result = self.lower()
        self.assertEqual(self.lower(4, code=409)['reason'], 'request_conflict')
        self.assertEqual(self.start(request_id='L1', code=409)['reason'], 'request_conflict')
        self.restart()
        self.assertEqual(self.get('L1'), result)
        self.assertEqual(self.tick(turn, 'P5')['sequence'], 5)

    def test_lower_to_zero_and_validate_range(self):
        turn = self.open_and_start()
        self.lower(True, code=400)
        self.lower(-1, code=400)
        self.assertEqual(self.lower(8, request_id='L-equal', code=409)['reason'], 'not_lower')
        result = self.lower(0)
        self.assertEqual((result['limit_seconds'], result['played_seconds']), (0, 0))
        self.assertEqual(self.tick(turn, 'S1', sound=False)['status'], 'silence')
        self.assertEqual(self.tick(turn, 'P1', code=409)['played_seconds'], 0)
        self.stop(turn)
        self.assert_excerpt('old-street', 'first-close', [])

    def test_tick_wins(self):
        gate = HeldDelivery('before', drop=False)
        with self.hold_lower(gate, 409) as (turn, response):
            self.assertEqual(self.get('L1', 202), {'status': 'pending', 'request_id': 'L1'})
            self.assertEqual(self.tick(turn, 'P5')['sequence'], 5)
            self.assertEqual(self.tick(turn, 'P6')['sequence'], 6)
        result = response.result()
        self.assertEqual((result['reason'], result['limit_seconds'], result['played_seconds']), ('already_played', 8, 6))
        self.assertEqual(self.get('L1', 409), result)
        self.assertEqual(self.tick(turn, 'P7')['sequence'], 7)
        self.stop(turn)
        self.assert_excerpt('old-street', 'first-close', [f'P{number}' for number in range(1, 8)])

    def test_lower_wins_with_lost_response(self):
        gate = HeldDelivery('after', drop=True)
        with self.hold_lower(gate, 202) as (turn, response):
            self.assertEqual(self.get('L1', 202), {'status': 'pending', 'request_id': 'L1'})
            self.assertEqual(self.tick(turn, 'P5')['sequence'], 5)
            self.assertEqual(self.tick(turn, 'P6', code=409)['reason'], 'limit_reached')
            self.stop(turn)
            self.open_round('river', 'open-river')
            other = self.start('river', 'mic-river')['turn_id']
            self.assertEqual(self.tick(other, 'R1', round_id='river')['sequence'], 1)
            self.stop(other, 'river', 'stop-river')
        self.assertEqual(response.result(), {'status': 'pending', 'request_id': 'L1'})
        self.restart()
        recovered = self.get('L1')
        self.assertEqual((recovered['limit_seconds'], recovered['played_seconds']), (5, 4))
        self.assertEqual(self.lower(), recovered)
        self.assertEqual(self.lower(4, code=409)['reason'], 'request_conflict')
        self.assert_excerpt('old-street', 'first-close', [f'P{number}' for number in range(1, 6)])
        self.assert_excerpt('river', 'second-close', ['R1'])

    def test_retry_after_undelivered_lowering(self):
        gate = HeldDelivery('before', drop=True)
        with self.hold_lower(gate, 202) as (turn, response):
            self.assertEqual(self.tick(turn, 'P5')['sequence'], 5)
            self.assertEqual(self.get('L1', 202)['status'], 'pending')
            self.assertEqual(self.lower(4, code=409)['reason'], 'request_conflict')
        self.assertEqual(response.result(), {'status': 'pending', 'request_id': 'L1'})
        self.restart()
        self.assertEqual(self.get('L1', 202)['status'], 'pending')
        self.assertEqual(self.tick(turn, 'P5')['sequence'], 5)
        recovered = self.lower()
        self.assertEqual((recovered['limit_seconds'], recovered['played_seconds']), (5, 5))
        self.assertEqual(self.get('L1'), recovered)
        self.assertEqual(self.tick(turn, 'P6', code=409)['reason'], 'limit_reached')
        self.stop(turn)
        self.assert_excerpt('old-street', 'first-close', [f'P{number}' for number in range(1, 6)])

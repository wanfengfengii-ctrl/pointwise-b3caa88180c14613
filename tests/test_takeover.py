import unittest

import takeover_fixture
from tests.support import HttpCase


class PositionModeCase(HttpCase):
    def start_positional(self, request_id='main', round_id='old-street'):
        self.open_round(round_id)
        return self.post(
            '/mic', 200, action='open', round_id=round_id,
            request_id=request_id, position_start=1,
        )

    def ptick(self, turn_id, tick_id, position, code=200, *, sound=True, round_id='old-street'):
        return self.post(
            '/ticks', code, round_id=round_id, turn_id=turn_id,
            tick_id=tick_id, sound=sound, position=position,
        )

    def takeover(self, request_id='backup', turn_id='main', code=200, *, round_id='old-street'):
        return self.post(
            '/mic/takeover', code, round_id=round_id,
            turn_id=turn_id, request_id=request_id,
        )

    def fill_main_four(self):
        self.start_positional()
        for position in range(1, 5):
            reply = self.ptick('main', f'M{position}', position)
            self.assertEqual((reply['status'], reply['sequence']), ('played', position))


class FixtureEntryTests(unittest.TestCase):
    def test_fixture_v2_takeover_six_seconds_and_reclaim(self):
        # The packaged HTTP scenario asserts that filling beat 5 leaves exactly
        # six played seconds and that every receipt survives a reopen.
        takeover_fixture.run('v2')

    def test_fixture_v1_ordinary_handoff(self):
        takeover_fixture.run('v1')

    def test_fixture_v1_gap_closeout(self):
        takeover_fixture.run('v1-gap')


class PositionReportTests(PositionModeCase):
    def test_out_of_order_positions_wait_then_cascade(self):
        self.start_positional()
        early = self.ptick('main', 'M3', 3, 202)
        self.assertIn(early['status'], ('pending', 'waiting'))
        self.ptick('main', 'M1', 1)
        still = self.ptick('main', 'M3', 3, 202)
        self.assertEqual(still['status'], 'waiting')
        fill_two = self.ptick('main', 'M2', 2)
        # Reporting beat 2 settles 2 and the waiting beat 3 in one cascade.
        self.assertEqual((fill_two['sequence'], fill_two['played_seconds']), (2, 3))
        released = self.ptick('main', 'M3', 3)
        self.assertEqual((released['turn_id'], released['tick_id'], released['sequence']),
                         ('main', 'M3', 3))

    def test_settled_replay_returns_actual_source_and_current_total(self):
        self.fill_main_four()
        self.lower(5)
        # Beat 5 plays (total 5); beat 6 is rejected at the ceiling.
        self.assertEqual(self.ptick('main', 'M5', 5)['played_seconds'], 5)
        blocked = self.ptick('main', 'M6', 6, 409)
        self.assertEqual((blocked['reason'], blocked['sequence'], blocked['played_seconds']),
                         ('limit_reached', None, 5))
        replay = self.ptick('main', 'M6', 6, 409)
        self.assertEqual(replay, blocked)
        fourth = self.ptick('main', 'M4-again', 4)
        self.assertEqual(
            (fourth['status'], fourth['turn_id'], fourth['tick_id'],
             fourth['position'], fourth['sequence']),
            ('played', 'main', 'M4', 4, 4),
        )

    def test_accepted_tick_id_binds_position_and_marker(self):
        self.fill_main_four()
        conflict_position = self.post(
            '/ticks', 409, round_id='old-street', turn_id='main',
            tick_id='M1', sound=True, position=2,
        )
        self.assertEqual(conflict_position['reason'], 'tick_conflict')
        conflict_marker = self.post(
            '/ticks', 409, round_id='old-street', turn_id='main',
            tick_id='M1', sound=False, position=1,
        )
        self.assertEqual(conflict_marker['reason'], 'tick_conflict')

    def test_alternate_waiting_id_keeps_first_provenance(self):
        self.fill_main_four()
        first = self.ptick('main', 'M6', 6, 202)
        alternate = self.ptick('main', 'M6B', 6, 202)
        self.assertEqual(first['status'], 'waiting')
        self.assertEqual(alternate['status'], 'waiting')
        self.ptick('main', 'M6X', 6, 409, sound=False)
        self.ptick('main', 'M5', 5)
        # The first candidate, not the alternate, is the actual beat-6 source.
        outcome = self.ptick('main', 'M6B', 6)
        self.assertEqual((outcome['turn_id'], outcome['tick_id'], outcome['sequence']),
                         ('main', 'M6', 6))

    def test_invalid_position_and_start_values(self):
        self.open_round()
        for bad in (0, 2, True, '1', 1.2, None):
            self.post('/mic', 400, action='open', round_id='old-street',
                      request_id=f'bad-{type(bad).__name__}-{bad}', position_start=bad)
        self.post('/mic', 200, action='open', round_id='old-street',
                  request_id='main', position_start=1)
        for bad in (0, -2, True, 1.5, '6', 2 ** 63, None):
            self.ptick('main', f'T{bad!r}', bad, 400)
        self.post('/ticks', 400, round_id='old-street', turn_id='main',
                  tick_id='missing-position', sound=True)

    def test_position_start_cannot_be_added_after_ordinary_open(self):
        self.open_round()
        self.start()  # ordinary first open, request id mic-1
        self.tick('mic-1', 'P1')
        self.stop('mic-1')
        refused = self.post('/mic', 409, action='open', round_id='old-street',
                            request_id='switch', position_start=1)
        self.assertEqual(refused['reason'], 'position_mode_locked')
        # Same number and params replay the fixed refusal.
        self.assertEqual(
            self.post('/mic', 409, action='open', round_id='old-street',
                      request_id='switch', position_start=1),
            refused,
        )
        # A fresh ordinary reopen still works.
        self.post('/mic', 200, action='open', round_id='old-street', request_id='mic-2')

    def test_ordinary_round_does_not_accept_position(self):
        turn = self.open_and_start()
        ordinary = self.tick(turn, 'P1')
        self.assertNotIn('position', ordinary)
        self.post('/ticks', 400, round_id='old-street', turn_id=turn,
                  tick_id='P2', sound=True, position=2)


class TakeoverTests(PositionModeCase):
    def test_cutoff_zero_and_backup_immediate(self):
        self.start_positional()
        result = self.takeover('bk')
        self.assertEqual((result['turn_id'], result['cutoff_position']), ('bk', 0))
        reply = self.ptick('bk', 'B1', 1)
        self.assertEqual((reply['sequence'], reply['played_seconds']), (1, 1))
        self.ptick('main', 'M1', 1, 409)

    def test_cutoff_six_when_gap_closed_before_takeover(self):
        self.fill_main_four()
        self.ptick('main', 'M6', 6, 202)
        self.ptick('main', 'M5', 5)
        result = self.takeover('bk')
        self.assertEqual(result['cutoff_position'], 6)
        for position in (4, 5, 6):
            reclaimed = self.ptick('bk', f'B{position}', position)
            self.assertEqual(
                (reclaimed['turn_id'], reclaimed['tick_id'], reclaimed['sequence']),
                ('main', f'M{position}', position),
            )
        self.stop('bk', request_id='stop-bk')
        clip = self.closeout('clip', 'old-street')
        self.assertEqual(clip['artifact']['played_seconds'], 6)
        self.assertEqual(
            [(t['turn_id'], t['tick_id']) for t in clip['artifact']['ticks']],
            [('main', f'M{i}') for i in range(1, 7)],
        )

    def test_silence_and_rejected_positions_reach_cutoff_without_seconds(self):
        self.start_positional()
        self.ptick('main', 'M1', 1)
        self.lower(1)
        silent = self.ptick('main', 'S2', 2, sound=False)
        self.assertEqual(silent['status'], 'silence')
        rejected = self.ptick('main', 'P3', 3, 409)
        self.assertEqual(rejected['reason'], 'limit_reached')
        result = self.takeover('bk')
        self.assertEqual(result['cutoff_position'], 3)
        silence_replay = self.ptick('bk', 'B2', 2, sound=False)
        self.assertEqual(
            (silence_replay['status'], silence_replay['turn_id'],
             silence_replay['tick_id'], silence_replay['sequence']),
            ('silence', 'main', 'S2', None),
        )
        replay = self.ptick('bk', 'B3', 3, 409)
        self.assertEqual(
            (replay['status'], replay['turn_id'], replay['tick_id'], replay['played_seconds']),
            ('rejected', 'main', 'P3', 1),
        )

    def test_old_candidates_are_disqualified_by_takeover(self):
        self.fill_main_four()
        self.ptick('main', 'M6', 6, 202)
        self.takeover('bk')
        # Main's M6 is dead; backup's own B6 is the live waiting candidate.
        self.ptick('bk', 'B6', 6, 202)
        filled = self.ptick('bk', 'B5', 5)
        self.assertEqual((filled['sequence'], filled['played_seconds']), (5, 6))
        released = self.ptick('bk', 'B6', 6)
        self.assertEqual((released['turn_id'], released['tick_id'], released['sequence']),
                         ('bk', 'B6', 6))

    def test_takeover_rejections_and_request_binding(self):
        # Ordinary round cannot be taken over.
        self.open_round()
        self.start()
        ordinary = self.takeover('t-ordinary', turn_id='mic-1', code=409)
        self.assertEqual(ordinary['reason'], 'takeover_unavailable')
        self.stop('mic-1', request_id='stop-ordinary')

        # The second round is opened fresh in position mode.
        self.open_round('river', 'open-river')
        self.post('/mic', 200, action='open', round_id='river',
                  request_id='pmain', position_start=1)
        wrong = self.takeover('t-wrong', turn_id='ghost', code=409, round_id='river')
        self.assertEqual(wrong['reason'], 'turn_not_current')
        ok = self.takeover('pone', turn_id='pmain', round_id='river')
        self.assertEqual(ok['turn_id'], 'pone')
        # Same number/params replays the exact terminal takeover result.
        self.assertEqual(self.takeover('pone', turn_id='pmain', round_id='river'), ok)
        self.assertEqual(self.get('pone'), ok)
        # Same number with changed parameters is a request conflict.
        conflict = self.takeover('pone', turn_id='other', code=409, round_id='river')
        self.assertEqual(conflict['reason'], 'request_conflict')
        # A fresh takeover number naming the new current term is refused once used.
        second = self.takeover('ptwo', turn_id='pone', code=409, round_id='river')
        self.assertEqual(second['status'], 'rejected')
        # Applying again from the old main term is also refused.
        self.takeover('pthree', turn_id='pmain', code=409, round_id='river')

    def test_handover_keeps_round_live_and_closeout_waiting(self):
        self.fill_main_four()
        waiting = self.closeout('clip', 'old-street', 202)
        self.assertEqual(waiting, {'status': 'waiting', 'request_id': 'clip'})
        self.takeover('bk')
        # A quiet pause during handover is not a closeout.
        still = self.closeout('clip', 'old-street', 202)
        self.assertEqual(still['status'], 'waiting')
        self.post('/rounds/open', 409, program_id='huaili',
                  round_id='river', request_id='open-river')
        self.ptick('bk', 'B5', 5)
        self.stop('bk', request_id='stop-bk')
        done = self.closeout('clip', 'old-street')
        self.assertEqual(done['artifact']['played_seconds'], 5)
        # Next round can now proceed with a fresh request number.
        self.open_round('river', 'open-river-2')

    def test_unfilled_gap_candidate_never_enters_excerpt_on_stop(self):
        self.start_positional()
        self.ptick('main', 'M1', 1)
        self.ptick('main', 'M3', 3, 202)  # waits on missing beat 2
        self.stop('main', request_id='stop-main')
        clip = self.closeout('clip', 'old-street')
        self.assertEqual(clip['artifact']['played_seconds'], 1)
        self.assertEqual(
            [(t['tick_id'], t['position']) for t in clip['artifact']['ticks']], [('M1', 1)],
        )

    def test_reopen_reclaims_same_takeover_and_closeout(self):
        self.fill_main_four()
        self.ptick('main', 'M6', 6, 202)
        takeover = self.takeover('bk')
        self.ptick('bk', 'B4', 4)
        self.ptick('bk', 'B6', 6, 202)
        filled = self.ptick('bk', 'B5', 5)
        self.assertEqual((filled['sequence'], filled['played_seconds']), (5, 6))
        self.stop('bk', request_id='stop-bk')
        clip = self.closeout('clip', 'old-street')
        self.assertEqual(
            [item['position'] for item in clip['artifact']['ticks']], [1, 2, 3, 4, 5, 6],
        )
        self.restart()
        self.assertEqual(self.get('bk'), takeover)
        self.assertEqual(self.get('clip'), clip)
        self.assertEqual(self.takeover('bk'), takeover)
        self.assertEqual(self.closeout('clip', 'old-street'), clip)

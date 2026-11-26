from booth.airtime import sound_fits
from booth.ledger import TickRecord, append_tick_result, find_tick, next_play_sequence
from booth.microphone import is_active_turn
from booth.observations import read_airtime_summary
from desk.requests import InputError, fields, reject, text


def classify_tick(sound, played_seconds, limit_seconds):
    if not sound:
        return 'silence'
    if sound_fits(played_seconds, limit_seconds):
        return 'played'
    return 'rejected'


def _reply(tick, played_seconds):
    reply = {**tick.evidence(), 'status': tick.status, 'played_seconds': played_seconds}
    if tick.status == 'rejected':
        reply['reason'] = 'limit_reached'
    return reply


def submit_tick(booth, body):
    fields(body, ('round_id', 'turn_id', 'tick_id', 'sound'))
    round_id = text(body['round_id'], 'round_id')
    turn_id = text(body['turn_id'], 'turn_id')
    tick_id = text(body['tick_id'], 'tick_id')
    sound = body['sound']
    if type(sound) is not bool:
        raise InputError('sound must be a boolean')
    with booth.write() as db:
        if not is_active_turn(db, round_id, turn_id):
            return reject('turn_not_current', round_id=round_id, turn_id=turn_id, tick_id=tick_id)
        summary = read_airtime_summary(db, round_id)
        played = summary['played_seconds']
        previous = find_tick(db, round_id, turn_id, tick_id)
        if previous is not None:
            if sound != previous.sound:
                return reject('tick_conflict', round_id=round_id, turn_id=turn_id, tick_id=tick_id)
            return _reply(previous, played)

        status = classify_tick(sound, played, summary['limit_seconds'])
        sequence = next_play_sequence(db, round_id) if status == 'played' else None
        tick = TickRecord(round_id, turn_id, tick_id, sound, status, sequence)
        append_tick_result(db, tick)
        return _reply(tick, played + (status == 'played'))

from booth.airtime import read_position_mode, sound_fits
from booth.ledger import (
    TickRecord,
    append_tick_result,
    count_played_ticks,
    find_tick,
    find_tick_at_position,
    next_play_sequence,
)
from booth.microphone import is_active_turn
from booth.observations import read_airtime_summary
from booth.positions import (
    find_report,
    find_turn_slot_candidate,
    first_candidate,
    insert_report,
    settle_ready_positions,
)
from desk.requests import InputError, fields, reject, seconds, text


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


def _waiting_reply(*, round_id, turn_id, tick_id, position, played_seconds):
    return {
        'status': 'waiting',
        'round_id': round_id,
        'turn_id': turn_id,
        'tick_id': tick_id,
        'position': position,
        'sequence': None,
        'played_seconds': played_seconds,
    }


def _settled_position_reply(db, round_id, position):
    outcome = find_tick_at_position(db, round_id, position)
    if outcome is None:
        return None
    # The cumulative total is always read at the time of this call.
    return _reply(outcome, count_played_ticks(db, round_id))


def _submit_position_tick(db, *, round_id, turn_id, tick_id, sound, position):
    report = find_report(db, round_id, turn_id, tick_id)
    if report is not None:
        # An accepted original tick id binds both its position and marker.
        if report.position != position or report.sound != sound:
            return reject(
                'tick_conflict', round_id=round_id, turn_id=turn_id,
                tick_id=tick_id, position=position,
            )
    else:
        settled = find_tick_at_position(db, round_id, position)
        if settled is not None:
            # A live term re-reporting a settled beat claims its real source.
            if bool(settled.sound) != sound:
                return reject(
                    'tick_conflict', round_id=round_id, turn_id=turn_id,
                    tick_id=tick_id, position=position,
                )
            insert_report(db, round_id, turn_id, tick_id, position, sound, 'alias')
        else:
            prior = find_turn_slot_candidate(db, round_id, turn_id, position)
            if prior is not None and prior.sound != sound:
                return reject(
                    'tick_conflict', round_id=round_id, turn_id=turn_id,
                    tick_id=tick_id, position=position,
                )
            insert_report(db, round_id, turn_id, tick_id, position, sound, 'candidate')

    settle_ready_positions(db, round_id)

    reply = _settled_position_reply(db, round_id, position)
    if reply is not None:
        return reply
    played_seconds = count_played_ticks(db, round_id)
    return _waiting_reply(
        round_id=round_id, turn_id=turn_id, tick_id=tick_id,
        position=position, played_seconds=played_seconds,
    )


def submit_tick(booth, body):
    fields(body, ('round_id', 'turn_id', 'tick_id', 'sound'), optional=('position',))
    round_id = text(body['round_id'], 'round_id')
    turn_id = text(body['turn_id'], 'turn_id')
    tick_id = text(body['tick_id'], 'tick_id')
    sound = body['sound']
    if type(sound) is not bool:
        raise InputError('sound must be a boolean')
    position = None
    if 'position' in body:
        position = seconds(body['position'], 'position', minimum=1)
    with booth.write() as db:
        if not is_active_turn(db, round_id, turn_id):
            return reject('turn_not_current', round_id=round_id, turn_id=turn_id, tick_id=tick_id)
        positional = read_position_mode(db, round_id)
        if positional:
            if position is None:
                raise InputError('position is required for a position-mode round')
            return _submit_position_tick(
                db, round_id=round_id, turn_id=turn_id, tick_id=tick_id,
                sound=sound, position=position,
            )
        if position is not None:
            raise InputError('position is only accepted in a position-mode round')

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

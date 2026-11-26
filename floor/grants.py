from booth.microphone import activate_turn, deactivate_turn
from closeout.excerpts import round_is_closed
from desk.redelivery import completed_request, finish_request
from desk.requests import InputError, bind_request, fields, reject, text
from floor.takeover import enable_position_mode, position_mode_enabled
from floor.turns import (
    current_turn, record_turn_started, record_turn_stopped, record_turn_stopping, reserve_turn,
)
from program.rounds import has_open_successor, read_round


def _has_any_turn(db, round_id):
    return db.execute(
        'SELECT 1 FROM speaker_turns WHERE round_id = ? LIMIT 1', (round_id,),
    ).fetchone() is not None


def _prepare_start(db, round_id, turn_id, wants_positions):
    item = read_round(db, round_id)
    if item is None or not item.opened:
        return reject('round_not_open')
    if round_is_closed(db, round_id) or has_open_successor(db, item):
        return reject('round_no_longer_current')
    live = current_turn(db, round_id)
    if live is None:
        # A fresh open after ordinary history cannot switch the round's mode.
        if wants_positions and _has_any_turn(db, round_id) \
                and not position_mode_enabled(db, round_id):
            return reject('position_mode_locked', round_id=round_id)
        reserve_turn(db, round_id, turn_id)
    elif live.turn_id != turn_id or live.state != 'reserved':
        return reject('microphone_in_use')
    return None


def _prepare_stop(db, round_id, turn_id, request_id):
    live = current_turn(db, round_id)
    if live is None or live.turn_id != turn_id:
        return reject('turn_not_current')
    if live.state == 'active':
        record_turn_stopping(db, turn_id, request_id)
    elif live.state != 'stopping' or live.stop_request_id != request_id:
        return reject('turn_not_available_for_stop')
    return None


def _change_microphone(host, booth, body, opening):
    required = ('round_id', 'request_id', 'action')
    fields(
        body,
        required if opening else (*required, 'turn_id'),
        optional=('position_start',) if opening else (),
    )
    round_id = text(body['round_id'], 'round_id')
    request_id = text(body['request_id'], 'request_id')
    turn_id = request_id if opening else text(body['turn_id'], 'turn_id')
    wants_positions = False
    if opening and 'position_start' in body:
        start = body['position_start']
        if type(start) is not int or start != 1:
            raise InputError('position_start must be the JSON integer 1')
        wants_positions = True

    with host.write() as db:
        if bind_request(db, request_id, 'mic', body) is None:
            return reject('request_conflict', request_id=request_id)
        completed = completed_request(db, request_id)
        if completed is not None:
            return completed
        failure = (_prepare_start(db, round_id, turn_id, wants_positions) if opening
                   else _prepare_stop(db, round_id, turn_id, request_id))
        if failure is not None:
            return finish_request(db, request_id, failure)

    # Keep lifecycle writers ordered while the booth commits its own change.
    # The reservation is already durable if the desk stops between the commits.
    with host.write() as db:
        completed = completed_request(db, request_id)
        if completed is not None:
            return completed
        item = read_round(db, round_id)
        if opening:
            positional = wants_positions or position_mode_enabled(db, round_id)
        with booth.write() as booth_db:
            if opening:
                activate_turn(
                    booth_db, round_id, turn_id, item.initial_limit_seconds, positional,
                )
            else:
                deactivate_turn(booth_db, round_id, turn_id)
        if opening:
            if wants_positions:
                enable_position_mode(db, round_id)
            record_turn_started(db, turn_id)
        else:
            record_turn_stopped(db, turn_id)
        return finish_request(db, request_id, {
            'status': 'ok', 'round_id': round_id, 'turn_id': turn_id,
            'action': body['action'],
        })


def open_microphone(host, booth, body):
    return _change_microphone(host, booth, body, opening=True)


def close_microphone(host, booth, body):
    return _change_microphone(host, booth, body, opening=False)

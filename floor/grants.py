from booth.microphone import activate_turn, deactivate_turn
from closeout.excerpts import round_is_closed
from desk.redelivery import completed_request, finish_request
from desk.requests import bind_request, fields, reject, text
from floor.turns import (
    current_turn, record_turn_started, record_turn_stopped, record_turn_stopping, reserve_turn,
)
from program.rounds import has_open_successor, read_round


def _prepare_start(db, round_id, turn_id):
    item = read_round(db, round_id)
    if item is None or not item.opened:
        return reject('round_not_open')
    if round_is_closed(db, round_id) or has_open_successor(db, item):
        return reject('round_no_longer_current')
    live = current_turn(db, round_id)
    if live is None:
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
    fields(body, required if opening else (*required, 'turn_id'))
    round_id = text(body['round_id'], 'round_id')
    request_id = text(body['request_id'], 'request_id')
    turn_id = request_id if opening else text(body['turn_id'], 'turn_id')

    with host.write() as db:
        if bind_request(db, request_id, 'mic', body) is None:
            return reject('request_conflict', request_id=request_id)
        completed = completed_request(db, request_id)
        if completed is not None:
            return completed
        failure = (_prepare_start(db, round_id, turn_id) if opening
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
        with booth.write() as booth_db:
            if opening:
                activate_turn(booth_db, round_id, turn_id, item.initial_limit_seconds)
            else:
                deactivate_turn(booth_db, round_id, turn_id)
        if opening:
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

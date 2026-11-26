from desk.redelivery import completed_request, finish_request
from desk.requests import bind_request, fields, reject, text
from floor.turns import current_turn, latest_stopped_turn
from program.calendar import list_round_order
from program.rounds import mark_round_open, read_round


def check_predecessors(db, item):
    for round_id in list_round_order(db, item.program_id)[:item.position - 1]:
        if current_turn(db, round_id) is not None or latest_stopped_turn(db, round_id) is None:
            return round_id
    return None


def open_round(db, body):
    fields(body, ('program_id', 'round_id', 'request_id'))
    program_id = text(body['program_id'], 'program_id')
    round_id = text(body['round_id'], 'round_id')
    request_id = text(body['request_id'], 'request_id')
    if bind_request(db, request_id, 'round.open', body) is None:
        return reject('request_conflict', request_id=request_id)
    completed = completed_request(db, request_id)
    if completed is not None:
        return completed

    item = read_round(db, round_id)
    if item is None or item.program_id != program_id:
        return finish_request(db, request_id, reject('unknown_round'))
    if item.opened:
        return finish_request(db, request_id, reject('round_already_open'))
    unfinished = check_predecessors(db, item)
    if unfinished is not None:
        return finish_request(db, request_id, reject('predecessor_unfinished', blocking_round_id=unfinished))
    mark_round_open(db, round_id)
    return finish_request(db, request_id, {'status': 'ok', 'round': read_round(db, round_id).public()})

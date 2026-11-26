from closeout.excerpts import round_is_closed
from desk.lookup import lookup_request
from desk.redelivery import completed_request, finish_request
from desk.requests import bind_request, fields, load_request, reject, seconds, text
from floor.decisions import evaluate_lowering, read_lower_decision, record_lower_decision
from program.rounds import has_open_successor, read_round


OPERATION = 'limit.lower'


def request_lower_limit(host, link, body):
    fields(body, ('request_id', 'round_id', 'limit_seconds'))
    request_id = text(body['request_id'], 'request_id')
    round_id = text(body['round_id'], 'round_id')
    seconds(body['limit_seconds'], 'limit_seconds')
    with host.write() as db:
        existing = load_request(db, request_id)
        if bind_request(db, request_id, OPERATION, body) is None:
            return reject('request_conflict', request_id=request_id)
        if existing is None:
            item = read_round(db, round_id)
            if item is None or not item.opened:
                return finish_request(db, request_id, reject('round_not_open'))
            if round_is_closed(db, round_id) or has_open_successor(db, item):
                return finish_request(db, request_id, reject('round_no_longer_current'))
    return resume_lower_limit(host, link, request_id)


def resume_lower_limit(host, link, request_id, *, deliver=True):
    with host.read() as db:
        request = load_request(db, request_id)
        completed = completed_request(db, request_id)
        if completed is not None or request is None or request.operation != OPERATION:
            return completed if completed is not None else lookup_request(db, request_id)
        round_id = request.arguments['round_id']
        item = read_round(db, round_id)

    # Waiting for the link cannot hold the desk or booth database open.
    try:
        if deliver:
            outcome = link.apply(
                request_id, round_id, request.arguments['limit_seconds'], item.initial_limit_seconds,
            )
        else:
            outcome = link.lookup(request_id)
    except TimeoutError:
        outcome = None

    if outcome is None:
        with host.read() as db:
            return lookup_request(db, request_id)

    with host.write() as db:
        completed = completed_request(db, request_id)
        if completed is not None:
            return completed
        result = read_lower_decision(db, request_id)
        if result is None:
            result = evaluate_lowering(request, outcome)
            record_lower_decision(db, request_id, result)
        return finish_request(db, request_id, result)

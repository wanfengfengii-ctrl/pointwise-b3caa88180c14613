from closeout.excerpts import RoundExcerpt, freeze_excerpt, load_excerpt
from closeout.program_total import compose_program_total, freeze_program_total, load_program_total
from closeout.reconcile import reconcile_round_playback
from closeout.scope import list_required_rounds, resolve_closeout_scope
from desk.receipts import record_pending
from desk.redelivery import completed_request, finish_request
from desk.requests import bind_request, reject, text
from floor.turns import current_turn, latest_stopped_turn


def _round_result(db, booth, request_id, scope):
    round_id = scope.round_id
    if load_excerpt(db, round_id) is None:
        stopped = latest_stopped_turn(db, round_id)
        if stopped is None or current_turn(db, round_id) is not None:
            return record_pending(db, request_id, 'waiting')
        with booth.read() as booth_db:
            ticks = reconcile_round_playback(booth_db, round_id, stopped.turn_id)
        if ticks is None:
            return record_pending(db, request_id, 'waiting')
        freeze_excerpt(db, RoundExcerpt(scope.program_id, round_id, len(ticks), ticks))
    return finish_request(db, request_id, {'status': 'ok'}, 'round', round_id)


def _program_result(db, request_id, scope):
    program_id = scope.program_id
    if load_program_total(db, program_id) is None:
        total = compose_program_total(db, program_id, list_required_rounds(db, scope))
        if total is None:
            return record_pending(db, request_id, 'waiting')
        freeze_program_total(db, total)
    return finish_request(db, request_id, {'status': 'ok'}, 'program', program_id)


def _close(host, booth, body, *, for_round):
    with host.write() as db:
        scope = resolve_closeout_scope(db, body, for_round=for_round)
        request_id = text(body['request_id'], 'request_id')
        if bind_request(db, request_id, 'closeout', body) is None:
            return reject('request_conflict', request_id=request_id)
        completed = completed_request(db, request_id)
        if completed is not None:
            return completed
        if scope is None:
            return finish_request(db, request_id, reject('unknown_closeout_scope'))
        if for_round:
            return _round_result(db, booth, request_id, scope)
        return _program_result(db, request_id, scope)


def close_round(host, booth, body):
    return _close(host, booth, body, for_round=True)


def close_program(host, body):
    return _close(host, None, body, for_round=False)

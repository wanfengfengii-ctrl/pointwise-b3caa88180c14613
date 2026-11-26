from booth.microphone import apply_takeover
from booth.positions import (
    read_booth_takeover,
    record_booth_takeover,
    settled_frontier,
)
from closeout.excerpts import round_is_closed
from desk.redelivery import completed_request, finish_request
from desk.requests import bind_request, fields, reject, text
from floor.turns import (
    current_turn,
    record_turn_started,
    record_turn_stopped,
    record_turn_stopping,
    reserve_turn,
)
from program.rounds import has_open_successor, read_round


TAKEOVER_OPERATION = 'mic.takeover'


SCHEMA = '''
CREATE TABLE IF NOT EXISTS round_position_modes (
    round_id TEXT PRIMARY KEY REFERENCES rounds(round_id),
    enabled INTEGER NOT NULL CHECK (enabled = 1)
);
CREATE TABLE IF NOT EXISTS mic_takeovers (
    round_id TEXT PRIMARY KEY REFERENCES rounds(round_id),
    request_id TEXT NOT NULL UNIQUE REFERENCES requests(request_id),
    from_turn_id TEXT NOT NULL,
    cutoff_position INTEGER NOT NULL CHECK (cutoff_position >= 0)
);
'''


def enable_position_mode(db, round_id):
    db.execute(
        'INSERT OR IGNORE INTO round_position_modes (round_id, enabled) VALUES (?, 1)',
        (round_id,),
    )


def position_mode_enabled(db, round_id):
    return db.execute(
        'SELECT 1 FROM round_position_modes WHERE round_id = ?', (round_id,),
    ).fetchone() is not None


def record_takeover(db, round_id, request_id, from_turn_id, cutoff_position):
    db.execute(
        'INSERT INTO mic_takeovers '
        '(round_id, request_id, from_turn_id, cutoff_position) VALUES (?, ?, ?, ?)',
        (round_id, request_id, from_turn_id, cutoff_position),
    )


def read_takeover(db, round_id):
    return db.execute(
        'SELECT * FROM mic_takeovers WHERE round_id = ?', (round_id,),
    ).fetchone()


def _prepare_takeover(db, round_id, main_turn, request_id):
    item = read_round(db, round_id)
    if item is None or not item.opened:
        return reject('round_not_open', round_id=round_id)
    if round_is_closed(db, round_id) or has_open_successor(db, item):
        return reject('round_no_longer_current', round_id=round_id)
    live = current_turn(db, round_id)
    if live is None or live.turn_id != main_turn:
        return reject('turn_not_current', round_id=round_id, turn_id=main_turn)
    if not position_mode_enabled(db, round_id):
        return reject('takeover_unavailable', round_id=round_id)
    prior = read_takeover(db, round_id)
    if prior is not None:
        return reject(
            'takeover_already_applied', round_id=round_id, turn_id=prior['request_id'],
        )
    if live.state == 'active':
        record_turn_stopping(db, main_turn, request_id)
    elif live.state != 'stopping' or live.stop_request_id != request_id:
        return reject('turn_not_available_for_takeover', round_id=round_id, turn_id=main_turn)
    return None


def request_takeover(host, booth, body):
    fields(body, ('round_id', 'turn_id', 'request_id'))
    round_id = text(body['round_id'], 'round_id')
    main_turn = text(body['turn_id'], 'turn_id')
    request_id = text(body['request_id'], 'request_id')

    # Phase one durably binds the request and reserves the handover on the main
    # term. A lost answer can be continued or reclaimed with the same request id.
    with host.write() as db:
        if bind_request(db, request_id, TAKEOVER_OPERATION, body) is None:
            return reject('request_conflict', request_id=request_id)
        completed = completed_request(db, request_id)
        if completed is not None:
            return completed
        failure = _prepare_takeover(db, round_id, main_turn, request_id)
        if failure is not None:
            return finish_request(db, request_id, failure)

    # Phase two switches the booth term atomically with reading the cutoff.
    with host.write() as db:
        completed = completed_request(db, request_id)
        if completed is not None:
            return completed
        live = current_turn(db, round_id)
        if live is None or live.turn_id != main_turn or live.state != 'stopping' \
                or live.stop_request_id != request_id:
            return finish_request(
                db, request_id, reject('turn_not_current', round_id=round_id, turn_id=main_turn),
            )
        with booth.write() as booth_db:
            prior_booth = read_booth_takeover(booth_db, round_id)
            if prior_booth is not None:
                # Recovery after a partial cross-store commit must return the
                # exact original cutoff, not a frontier backup has since moved.
                cutoff_position = prior_booth['cutoff_position']
            else:
                cutoff_position = settled_frontier(booth_db, round_id)
            apply_takeover(booth_db, round_id, main_turn, request_id)
            record_booth_takeover(
                booth_db, round_id, request_id, main_turn, cutoff_position,
            )
        record_turn_stopped(db, main_turn)
        reserve_turn(db, round_id, request_id)
        record_turn_started(db, request_id)
        record_takeover(db, round_id, request_id, main_turn, cutoff_position)
        result = {
            'status': 'ok',
            'round_id': round_id,
            'turn_id': request_id,
            'cutoff_position': cutoff_position,
        }
        return finish_request(db, request_id, result)

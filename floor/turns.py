from dataclasses import dataclass


SCHEMA = '''
CREATE TABLE IF NOT EXISTS speaker_turns (
    turn_id TEXT PRIMARY KEY REFERENCES requests(request_id),
    round_id TEXT NOT NULL REFERENCES rounds(round_id),
    turn_number INTEGER NOT NULL CHECK (turn_number > 0),
    state TEXT NOT NULL CHECK (state IN ('reserved', 'active', 'stopping', 'stopped')),
    stop_request_id TEXT REFERENCES requests(request_id),
    CHECK ((state IN ('stopping', 'stopped')) = (stop_request_id IS NOT NULL)),
    UNIQUE (round_id, turn_number)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_live_turn ON speaker_turns(round_id) WHERE state <> 'stopped';
'''


@dataclass(frozen=True)
class SpeakerTurn:
    turn_id: str
    round_id: str
    turn_number: int
    state: str
    stop_request_id: str | None


def _decode(row):
    return SpeakerTurn(**dict(row)) if row else None


def reserve_turn(db, round_id, turn_id):
    number = db.execute(
        'SELECT coalesce(max(turn_number), 0) + 1 FROM speaker_turns WHERE round_id = ?', (round_id,),
    ).fetchone()[0]
    db.execute(
        'INSERT INTO speaker_turns (turn_id, round_id, turn_number, state) VALUES (?, ?, ?, ?)',
        (turn_id, round_id, number, 'reserved'),
    )
    return SpeakerTurn(turn_id, round_id, number, 'reserved', None)


def current_turn(db, round_id):
    return _decode(db.execute(
        "SELECT * FROM speaker_turns WHERE round_id = ? AND state <> 'stopped'", (round_id,),
    ).fetchone())


def latest_stopped_turn(db, round_id):
    return _decode(db.execute(
        "SELECT * FROM speaker_turns WHERE round_id = ? AND state = 'stopped' "
        'ORDER BY turn_number DESC LIMIT 1', (round_id,),
    ).fetchone())


def record_turn_started(db, turn_id):
    _advance_turn(db, turn_id, 'reserved', 'active')


def record_turn_stopping(db, turn_id, request_id):
    changed = db.execute(
        "UPDATE speaker_turns SET state = 'stopping', stop_request_id = ? "
        "WHERE turn_id = ? AND state = 'active'", (request_id, turn_id),
    ).rowcount
    if changed != 1:
        raise RuntimeError('cannot reserve a stop for an inactive turn')


def record_turn_stopped(db, turn_id):
    _advance_turn(db, turn_id, 'stopping', 'stopped')


def _advance_turn(db, turn_id, current, target):
    changed = db.execute(
        'UPDATE speaker_turns SET state = ? WHERE turn_id = ? AND state = ?',
        (target, turn_id, current),
    ).rowcount
    if changed != 1:
        raise RuntimeError(f'cannot move turn from {current} to {target}')

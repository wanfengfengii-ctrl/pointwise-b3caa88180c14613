from dataclasses import dataclass

from booth.airtime import initialize_airtime


SCHEMA = '''
CREATE TABLE IF NOT EXISTS booth_microphones (
    round_id TEXT PRIMARY KEY REFERENCES airtime(round_id),
    turn_id TEXT NOT NULL UNIQUE,
    active INTEGER NOT NULL CHECK (active IN (0, 1))
);
'''


@dataclass(frozen=True)
class MicrophoneState:
    turn_id: str
    active: bool


def read_turn_state(db, round_id):
    row = db.execute(
        'SELECT turn_id, active FROM booth_microphones WHERE round_id = ?', (round_id,),
    ).fetchone()
    return MicrophoneState(row['turn_id'], bool(row['active'])) if row else None


def is_active_turn(db, round_id, turn_id):
    state = read_turn_state(db, round_id)
    return state is not None and state.active and state.turn_id == turn_id


def activate_turn(db, round_id, turn_id, initial_limit_seconds):
    state = read_turn_state(db, round_id)
    if state is not None:
        if state.active and state.turn_id == turn_id:
            return
        if state.active or state.turn_id == turn_id:
            raise RuntimeError('cannot activate a conflicting microphone turn')
    initialize_airtime(db, round_id, initial_limit_seconds)
    db.execute(
        'INSERT INTO booth_microphones (round_id, turn_id, active) VALUES (?, ?, 1) '
        'ON CONFLICT(round_id) DO UPDATE SET turn_id = excluded.turn_id, active = 1',
        (round_id, turn_id),
    )


def deactivate_turn(db, round_id, turn_id):
    state = read_turn_state(db, round_id)
    if state is None or state.turn_id != turn_id:
        raise RuntimeError('cannot stop a conflicting microphone turn')
    if state.active:
        db.execute('UPDATE booth_microphones SET active = 0 WHERE round_id = ?', (round_id,))

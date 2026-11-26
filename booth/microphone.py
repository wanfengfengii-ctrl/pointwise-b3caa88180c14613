from dataclasses import dataclass

from booth.airtime import initialize_airtime, set_position_mode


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


def activate_turn(db, round_id, turn_id, initial_limit_seconds, position_mode=False):
    state = read_turn_state(db, round_id)
    if state is not None:
        if state.active and state.turn_id == turn_id:
            initialize_airtime(db, round_id, initial_limit_seconds)
            set_position_mode(db, round_id, position_mode)
            return
        if state.active or state.turn_id == turn_id:
            raise RuntimeError('cannot activate a conflicting microphone turn')
    initialize_airtime(db, round_id, initial_limit_seconds)
    set_position_mode(db, round_id, position_mode)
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
    # A stood-down term can no longer drive its waiting candidates to settlement.
    db.execute(
        "UPDATE position_reports SET disposition = 'disqualified' "
        "WHERE round_id = ? AND turn_id = ? AND disposition = 'candidate'",
        (round_id, turn_id),
    )


def apply_takeover(db, round_id, from_turn_id, backup_turn_id):
    """Atomically switch the live booth term and invalidate old candidates."""
    state = read_turn_state(db, round_id)
    if state is not None and state.turn_id == backup_turn_id and state.active:
        return
    if state is None or state.turn_id != from_turn_id or not state.active:
        raise RuntimeError('cannot take over from a non-active main turn')
    db.execute(
        "UPDATE position_reports SET disposition = 'disqualified' "
        "WHERE round_id = ? AND turn_id = ? AND disposition = 'candidate'",
        (round_id, from_turn_id),
    )
    db.execute(
        'UPDATE booth_microphones SET turn_id = ?, active = 1 WHERE round_id = ?',
        (backup_turn_id, round_id),
    )

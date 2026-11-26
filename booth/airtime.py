from dataclasses import dataclass

from booth.ledger import count_played_ticks


SCHEMA = '''
CREATE TABLE IF NOT EXISTS airtime (
    round_id TEXT PRIMARY KEY,
    limit_seconds INTEGER NOT NULL CHECK (limit_seconds >= 0),
    position_mode INTEGER NOT NULL DEFAULT 0 CHECK (position_mode IN (0, 1))
);
CREATE TABLE IF NOT EXISTS applied_lowerings (
    request_id TEXT PRIMARY KEY,
    round_id TEXT NOT NULL REFERENCES airtime(round_id),
    requested_seconds INTEGER NOT NULL CHECK (requested_seconds >= 0),
    effective_seconds INTEGER NOT NULL CHECK (effective_seconds >= 0),
    played_seconds INTEGER NOT NULL CHECK (played_seconds >= 0),
    reason TEXT CHECK (reason IN ('not_lower', 'already_played'))
);
'''


@dataclass(frozen=True)
class LimitOutcome:
    request_id: str
    round_id: str
    requested_seconds: int
    effective_seconds: int
    played_seconds: int
    reason: str | None


def initialize_airtime(db, round_id, initial_limit_seconds):
    db.execute(
        'INSERT INTO airtime (round_id, limit_seconds) VALUES (?, ?) '
        'ON CONFLICT(round_id) DO NOTHING', (round_id, initial_limit_seconds),
    )


def read_effective_limit(db, round_id):
    row = db.execute('SELECT limit_seconds FROM airtime WHERE round_id = ?', (round_id,)).fetchone()
    return row['limit_seconds'] if row else None


def read_position_mode(db, round_id):
    row = db.execute('SELECT position_mode FROM airtime WHERE round_id = ?', (round_id,)).fetchone()
    return bool(row['position_mode']) if row is not None else False


def set_position_mode(db, round_id, enabled):
    db.execute(
        'UPDATE airtime SET position_mode = ? WHERE round_id = ?',
        (1 if enabled else 0, round_id),
    )


def set_effective_limit(db, round_id, limit_seconds):
    db.execute('UPDATE airtime SET limit_seconds = ? WHERE round_id = ?', (limit_seconds, round_id))


def sound_fits(played_seconds, limit_seconds):
    return played_seconds + 1 <= limit_seconds


def _read_outcome(db, request_id):
    row = db.execute(
        'SELECT * FROM applied_lowerings WHERE request_id = ?', (request_id,),
    ).fetchone()
    return LimitOutcome(**dict(row)) if row else None


class BoothLimitLink:
    def __init__(self, store):
        self.store = store

    def lookup(self, request_id):
        with self.store.read() as db:
            return _read_outcome(db, request_id)

    def apply(self, request_id, round_id, requested_seconds, initial_limit_seconds):
        with self.store.write() as db:
            original = _read_outcome(db, request_id)
            if original is not None:
                if (original.round_id, original.requested_seconds) != (round_id, requested_seconds):
                    raise RuntimeError('conflicting request at booth')
                return original

            initialize_airtime(db, round_id, initial_limit_seconds)
            effective = read_effective_limit(db, round_id)
            played = count_played_ticks(db, round_id)
            reason = None
            if requested_seconds >= effective:
                reason = 'not_lower'
            elif played > requested_seconds:
                reason = 'already_played'
            else:
                effective = requested_seconds
                set_effective_limit(db, round_id, effective)
            db.execute(
                'INSERT INTO applied_lowerings '
                '(request_id, round_id, requested_seconds, effective_seconds, played_seconds, reason) '
                'VALUES (?, ?, ?, ?, ?, ?)',
                (request_id, round_id, requested_seconds, effective, played, reason),
            )
            return LimitOutcome(request_id, round_id, requested_seconds, effective, played, reason)

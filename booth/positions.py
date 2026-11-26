from dataclasses import dataclass

from booth.airtime import read_effective_limit, sound_fits
from booth.ledger import (
    TickRecord,
    append_tick_result,
    count_played_ticks,
    next_play_sequence,
)


SCHEMA = '''
CREATE TABLE IF NOT EXISTS position_reports (
    round_id TEXT NOT NULL REFERENCES airtime(round_id),
    turn_id TEXT NOT NULL,
    tick_id TEXT NOT NULL,
    position INTEGER NOT NULL CHECK (position >= 1),
    sound INTEGER NOT NULL CHECK (sound IN (0, 1)),
    disposition TEXT NOT NULL
        CHECK (disposition IN ('candidate', 'actual', 'alias', 'disqualified')),
    PRIMARY KEY (round_id, turn_id, tick_id)
);
CREATE INDEX IF NOT EXISTS position_reports_slot_idx
    ON position_reports (round_id, position);
CREATE TABLE IF NOT EXISTS booth_takeovers (
    round_id TEXT PRIMARY KEY REFERENCES airtime(round_id),
    request_id TEXT NOT NULL,
    from_turn_id TEXT NOT NULL,
    cutoff_position INTEGER NOT NULL CHECK (cutoff_position >= 0)
);
'''


def read_booth_takeover(db, round_id):
    return db.execute(
        'SELECT * FROM booth_takeovers WHERE round_id = ?', (round_id,),
    ).fetchone()


def record_booth_takeover(db, round_id, request_id, from_turn_id, cutoff_position):
    db.execute(
        'INSERT OR IGNORE INTO booth_takeovers '
        '(round_id, request_id, from_turn_id, cutoff_position) VALUES (?, ?, ?, ?)',
        (round_id, request_id, from_turn_id, cutoff_position),
    )


@dataclass(frozen=True)
class PositionReport:
    round_id: str
    turn_id: str
    tick_id: str
    position: int
    sound: bool
    disposition: str


def _decode(row):
    values = dict(row)
    values['sound'] = bool(values['sound'])
    return PositionReport(**values)


def find_report(db, round_id, turn_id, tick_id):
    row = db.execute(
        'SELECT * FROM position_reports WHERE round_id = ? AND turn_id = ? AND tick_id = ?',
        (round_id, turn_id, tick_id),
    ).fetchone()
    return _decode(row) if row else None


def insert_report(db, round_id, turn_id, tick_id, position, sound, disposition):
    db.execute(
        'INSERT INTO position_reports '
        '(round_id, turn_id, tick_id, position, sound, disposition) '
        'VALUES (?, ?, ?, ?, ?, ?)',
        (round_id, turn_id, tick_id, position, int(sound), disposition),
    )


def find_turn_slot_candidate(db, round_id, turn_id, position):
    """Existing live candidate from this same reporting term at the slot."""
    row = db.execute(
        "SELECT * FROM position_reports "
        "WHERE round_id = ? AND turn_id = ? AND position = ? AND disposition = 'candidate' "
        'ORDER BY rowid LIMIT 1',
        (round_id, turn_id, position),
    ).fetchone()
    return _decode(row) if row else None


def first_candidate(db, round_id, position):
    """First accepted candidate still eligible for the slot, in arrival order."""
    row = db.execute(
        "SELECT * FROM position_reports "
        "WHERE round_id = ? AND position = ? AND disposition = 'candidate' "
        'ORDER BY rowid LIMIT 1',
        (round_id, position),
    ).fetchone()
    return _decode(row) if row else None


def disqualify_turn_candidates(db, round_id, turn_id):
    """A stood-down station's unsettled candidates lose their slot claims."""
    db.execute(
        "UPDATE position_reports SET disposition = 'disqualified' "
        "WHERE round_id = ? AND turn_id = ? AND disposition = 'candidate'",
        (round_id, turn_id),
    )


def settled_positions(db, round_id):
    return {
        row[0]
        for row in db.execute(
            'SELECT position FROM ticks WHERE round_id = ? AND position IS NOT NULL',
            (round_id,),
        )
    }


def settled_frontier(db, round_id):
    """Tail of the continuously settled positions (0 when beat 1 is not set)."""
    positions = settled_positions(db, round_id)
    frontier = 0
    while frontier + 1 in positions:
        frontier += 1
    return frontier


def classify_position(sound, played_seconds, limit_seconds):
    if not sound:
        return 'silence'
    if sound_fits(played_seconds, limit_seconds):
        return 'played'
    return 'rejected'


def settle_ready_positions(db, round_id):
    """Settle every contiguous slot whose first candidate has arrived.

    Each position has exactly one ending: played, silence or limit-rejected.
    Only a played ending consumes one second and a play sequence. The effective
    limit at the moment each position settles decides its ending.
    """
    limit_seconds = read_effective_limit(db, round_id)
    played_seconds = count_played_ticks(db, round_id)
    frontier = settled_frontier(db, round_id)
    settled = []
    while True:
        position = frontier + 1
        candidate = first_candidate(db, round_id, position)
        if candidate is None:
            break
        status = classify_position(candidate.sound, played_seconds, limit_seconds)
        sequence = next_play_sequence(db, round_id) if status == 'played' else None
        tick = TickRecord(
            round_id, candidate.turn_id, candidate.tick_id, candidate.sound,
            status, sequence, position,
        )
        append_tick_result(db, tick)
        db.execute(
            "UPDATE position_reports SET disposition = 'actual' "
            'WHERE round_id = ? AND turn_id = ? AND tick_id = ?',
            (round_id, candidate.turn_id, candidate.tick_id),
        )
        # Any later same-marker candidates at this slot now alias its ending.
        db.execute(
            "UPDATE position_reports SET disposition = 'alias' "
            "WHERE round_id = ? AND position = ? AND disposition = 'candidate'",
            (round_id, position),
        )
        if status == 'played':
            played_seconds += 1
        frontier = position
        settled.append(tick)
    return settled

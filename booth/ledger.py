from dataclasses import dataclass


SCHEMA = '''
CREATE TABLE IF NOT EXISTS ticks (
    round_id TEXT NOT NULL REFERENCES airtime(round_id),
    turn_id TEXT NOT NULL,
    tick_id TEXT NOT NULL,
    sound INTEGER NOT NULL CHECK (sound IN (0, 1)),
    status TEXT NOT NULL CHECK (status IN ('played', 'silence', 'rejected')),
    sequence INTEGER CHECK (sequence > 0),
    position INTEGER CHECK (position >= 1),
    CHECK ((status = 'played') = (sequence IS NOT NULL)),
    CHECK ((status = 'silence') = (sound = 0)),
    PRIMARY KEY (round_id, turn_id, tick_id),
    UNIQUE (round_id, sequence),
    UNIQUE (round_id, position)
);
'''


@dataclass(frozen=True)
class TickRecord:
    round_id: str
    turn_id: str
    tick_id: str
    sound: bool
    status: str
    sequence: int | None
    position: int | None = None

    def evidence(self):
        data = {'round_id': self.round_id, 'turn_id': self.turn_id,
                'tick_id': self.tick_id, 'sequence': self.sequence}
        # Ordinary rounds keep their original evidence shape exactly; only
        # position-mode outcomes carry the on-site beat position.
        if self.position is not None:
            data['position'] = self.position
        return data


def _decode(row):
    values = dict(row)
    values['sound'] = bool(values['sound'])
    return TickRecord(**values)


def find_tick(db, round_id, turn_id, tick_id):
    row = db.execute(
        'SELECT * FROM ticks WHERE round_id = ? AND turn_id = ? AND tick_id = ?',
        (round_id, turn_id, tick_id),
    ).fetchone()
    return _decode(row) if row else None


def find_tick_at_position(db, round_id, position):
    row = db.execute(
        'SELECT * FROM ticks WHERE round_id = ? AND position = ?',
        (round_id, position),
    ).fetchone()
    return _decode(row) if row else None


def append_tick_result(db, tick):
    db.execute(
        'INSERT INTO ticks '
        '(round_id, turn_id, tick_id, sound, status, sequence, position) '
        'VALUES (?, ?, ?, ?, ?, ?, ?)',
        (tick.round_id, tick.turn_id, tick.tick_id, int(tick.sound),
         tick.status, tick.sequence, tick.position),
    )


def count_played_ticks(db, round_id):
    return db.execute(
        'SELECT count(sequence) FROM ticks WHERE round_id = ? AND sequence IS NOT NULL', (round_id,),
    ).fetchone()[0]


def next_play_sequence(db, round_id):
    return db.execute(
        'SELECT coalesce(max(sequence), 0) + 1 FROM ticks WHERE round_id = ?', (round_id,),
    ).fetchone()[0]


def read_played_ticks(db, round_id):
    rows = db.execute(
        'SELECT * FROM ticks WHERE round_id = ? AND sequence IS NOT NULL ORDER BY sequence', (round_id,),
    )
    return [_decode(row) for row in rows]

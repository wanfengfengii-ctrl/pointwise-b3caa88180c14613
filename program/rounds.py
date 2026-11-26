from dataclasses import asdict, dataclass


SCHEMA = '''
CREATE TABLE IF NOT EXISTS rounds (
    round_id TEXT PRIMARY KEY,
    program_id TEXT NOT NULL REFERENCES programs(program_id),
    position INTEGER NOT NULL CHECK (position > 0),
    title TEXT NOT NULL,
    initial_limit_seconds INTEGER NOT NULL CHECK (initial_limit_seconds > 0),
    opened INTEGER NOT NULL DEFAULT 0 CHECK (opened IN (0, 1)),
    UNIQUE (program_id, position)
);
'''


@dataclass(frozen=True)
class AgendaRound:
    round_id: str
    program_id: str
    position: int
    title: str
    initial_limit_seconds: int
    opened: bool = False

    def public(self):
        return asdict(self)


def _decode(row):
    values = dict(row)
    values['opened'] = bool(values['opened'])
    return AgendaRound(**values)


def read_round(db, round_id):
    row = db.execute('SELECT * FROM rounds WHERE round_id = ?', (round_id,)).fetchone()
    return _decode(row) if row else None


def list_program_rounds(db, program_id):
    rows = db.execute(
        'SELECT * FROM rounds WHERE program_id = ? ORDER BY position', (program_id,)
    )
    return [_decode(row) for row in rows]


def save_planned_rounds(db, program_id, rounds):
    fixed = {item.round_id for item in list_program_rounds(db, program_id) if item.opened}
    db.execute('DELETE FROM rounds WHERE program_id = ? AND opened = 0', (program_id,))
    db.executemany(
        'INSERT INTO rounds (round_id, program_id, position, title, initial_limit_seconds) '
        'VALUES (?, ?, ?, ?, ?)',
        [(item.round_id, program_id, item.position, item.title, item.initial_limit_seconds)
         for item in rounds if item.round_id not in fixed],
    )


def mark_round_open(db, round_id):
    db.execute('UPDATE rounds SET opened = 1 WHERE round_id = ?', (round_id,))


def has_open_successor(db, item):
    return db.execute(
        'SELECT 1 FROM rounds WHERE program_id = ? AND position > ? AND opened = 1 LIMIT 1',
        (item.program_id, item.position),
    ).fetchone() is not None

import json
from dataclasses import asdict, dataclass


SCHEMA = '''
CREATE TABLE IF NOT EXISTS excerpts (
    round_id TEXT PRIMARY KEY REFERENCES rounds(round_id),
    artifact TEXT NOT NULL
);
'''


@dataclass(frozen=True)
class RoundExcerpt:
    program_id: str
    round_id: str
    played_seconds: int
    ticks: list[dict]

    def public(self):
        return asdict(self)


def freeze_excerpt(db, excerpt):
    db.execute('INSERT INTO excerpts (round_id, artifact) VALUES (?, ?)',
               (excerpt.round_id, json.dumps(excerpt.public(), ensure_ascii=False)))


def load_excerpt(db, round_id):
    row = db.execute('SELECT artifact FROM excerpts WHERE round_id = ?', (round_id,)).fetchone()
    return RoundExcerpt(**json.loads(row['artifact'])) if row else None


def round_is_closed(db, round_id):
    return db.execute('SELECT 1 FROM excerpts WHERE round_id = ?', (round_id,)).fetchone() is not None

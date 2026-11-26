import json
from dataclasses import asdict, dataclass

from closeout.excerpts import load_excerpt


SCHEMA = '''
CREATE TABLE IF NOT EXISTS program_totals (
    program_id TEXT PRIMARY KEY REFERENCES programs(program_id),
    artifact TEXT NOT NULL
);
'''


@dataclass(frozen=True)
class ProgramTotal:
    program_id: str
    played_seconds: int
    rounds: list[dict]

    def public(self):
        return asdict(self)


def compose_program_total(db, program_id, round_ids):
    excerpts = []
    for round_id in round_ids:
        excerpt = load_excerpt(db, round_id)
        if excerpt is None or excerpt.program_id != program_id:
            return None
        excerpts.append(excerpt)
    return ProgramTotal(program_id, sum(item.played_seconds for item in excerpts),
                        [item.public() for item in excerpts])


def freeze_program_total(db, total):
    db.execute('INSERT INTO program_totals (program_id, artifact) VALUES (?, ?)',
               (total.program_id, json.dumps(total.public(), ensure_ascii=False)))


def load_program_total(db, program_id):
    row = db.execute('SELECT artifact FROM program_totals WHERE program_id = ?', (program_id,)).fetchone()
    return ProgramTotal(**json.loads(row['artifact'])) if row else None

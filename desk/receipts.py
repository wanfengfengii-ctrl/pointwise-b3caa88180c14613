import json
from dataclasses import dataclass


SCHEMA = '''
CREATE TABLE IF NOT EXISTS receipts (
    request_id TEXT PRIMARY KEY REFERENCES requests(request_id),
    result TEXT NOT NULL,
    artifact_kind TEXT,
    artifact_id TEXT,
    CHECK ((artifact_kind IS NULL) = (artifact_id IS NULL)),
    CHECK (artifact_kind IN ('round', 'program'))
);
'''


@dataclass(frozen=True)
class Receipt:
    request_id: str
    result: dict
    artifact_kind: str | None
    artifact_id: str | None


def record_pending(db, request_id, status):
    db.execute('UPDATE requests SET pending_status = ? WHERE request_id = ?', (status, request_id))
    return {'status': status, 'request_id': request_id}


def publish_receipt(db, request_id, result, artifact_kind=None, artifact_id=None):
    if result['status'] not in ('ok', 'rejected'):
        raise ValueError('a receipt requires a terminal result')
    if result['status'] == 'rejected' and artifact_kind is not None:
        raise ValueError('a rejected request has no artifact')
    db.execute(
        'INSERT INTO receipts (request_id, result, artifact_kind, artifact_id) VALUES (?, ?, ?, ?)',
        (request_id, json.dumps(result, ensure_ascii=False), artifact_kind, artifact_id),
    )
    return Receipt(request_id, result, artifact_kind, artifact_id)


def load_receipt(db, request_id):
    row = db.execute('SELECT * FROM receipts WHERE request_id = ?', (request_id,)).fetchone()
    if row is None:
        return None
    return Receipt(request_id, json.loads(row['result']), row['artifact_kind'], row['artifact_id'])

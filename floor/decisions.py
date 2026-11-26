import json


SCHEMA = '''
CREATE TABLE IF NOT EXISTS lower_decisions (
    request_id TEXT PRIMARY KEY REFERENCES requests(request_id),
    confirmed_result TEXT NOT NULL
);
'''


def evaluate_lowering(request, outcome):
    if (outcome.request_id, outcome.round_id, outcome.requested_seconds) != (
        request.request_id, request.arguments['round_id'], request.arguments['limit_seconds'],
    ):
        raise RuntimeError('booth decision does not match the registered request')
    reply = {
        'status': 'ok' if outcome.reason is None else 'rejected',
        'round_id': outcome.round_id,
        'requested_seconds': outcome.requested_seconds,
        'limit_seconds': outcome.effective_seconds,
        'played_seconds': outcome.played_seconds,
    }
    if outcome.reason is not None:
        reply['reason'] = outcome.reason
    return reply


def record_lower_decision(db, request_id, result):
    db.execute(
        'INSERT INTO lower_decisions (request_id, confirmed_result) VALUES (?, ?)',
        (request_id, json.dumps(result, ensure_ascii=False)),
    )


def read_lower_decision(db, request_id):
    row = db.execute(
        'SELECT confirmed_result FROM lower_decisions WHERE request_id = ?', (request_id,),
    ).fetchone()
    return json.loads(row['confirmed_result']) if row else None

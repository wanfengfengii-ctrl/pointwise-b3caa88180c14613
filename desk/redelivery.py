from closeout.excerpts import load_excerpt
from closeout.program_total import load_program_total
from desk.receipts import load_receipt, publish_receipt


def read_fixed_artifact(db, kind, artifact_id):
    loaders = {'round': load_excerpt, 'program': load_program_total}
    artifact = loaders[kind](db, artifact_id)
    if artifact is None:
        raise RuntimeError('receipt refers to a missing closeout')
    return artifact.public()


def replay_receipt(db, receipt):
    reply = {**receipt.result, 'receipt': {'request_id': receipt.request_id}}
    if receipt.artifact_kind is not None:
        reference = {'kind': receipt.artifact_kind, 'id': receipt.artifact_id}
        reply['receipt']['artifact_ref'] = reference
        reply['artifact'] = read_fixed_artifact(db, receipt.artifact_kind, receipt.artifact_id)
    return reply


def completed_request(db, request_id):
    receipt = load_receipt(db, request_id)
    return replay_receipt(db, receipt) if receipt else None


def finish_request(db, request_id, result, artifact_kind=None, artifact_id=None):
    receipt = publish_receipt(db, request_id, result, artifact_kind, artifact_id)
    return replay_receipt(db, receipt)

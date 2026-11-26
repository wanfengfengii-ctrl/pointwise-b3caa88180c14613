from desk.redelivery import completed_request
from desk.requests import load_request


def lookup_request(db, request_id):
    request = load_request(db, request_id)
    if request is None:
        return {'status': 'not_found', 'request_id': request_id}
    completed = completed_request(db, request_id)
    if completed is not None:
        return completed
    return {'status': request.pending_status, 'request_id': request_id}

import json
from pathlib import Path

from program.agenda import register_agenda, validate_agenda
from program.calendar import read_program


SAMPLE_PATH = Path(__file__).resolve().parent.parent / 'sample-agenda.json'


def load_sample_agenda():
    with SAMPLE_PATH.open(encoding='utf-8') as source:
        return json.load(source)


def initialize_sample(db):
    body = load_sample_agenda()
    program_id, _ = validate_agenda(body)
    if read_program(db, program_id) is not None:
        return False
    result = register_agenda(db, body)
    if result['status'] != 'ok':
        raise ValueError(f'Sample agenda rejected: {result["reason"]}')
    return True

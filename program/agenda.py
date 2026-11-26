from dataclasses import replace

from closeout.program_total import load_program_total
from desk.requests import InputError, fields, reject, seconds, text
from program.calendar import create_program, read_program
from program.rounds import AgendaRound, list_program_rounds, read_round, save_planned_rounds


def validate_agenda(body):
    fields(body, ('program_id', 'rounds'))
    program_id = text(body['program_id'], 'program_id')
    items = body['rounds']
    if not isinstance(items, list) or not items:
        raise InputError('rounds must be a nonempty list')
    planned = []
    seen = set()
    for position, item in enumerate(items, 1):
        fields(item, ('round_id', 'title', 'initial_limit_seconds'))
        round_id = text(item['round_id'], 'round_id')
        if round_id in seen:
            raise InputError('round_id is repeated')
        seen.add(round_id)
        planned.append(AgendaRound(
            round_id, program_id, position, text(item['title'], 'title'),
            seconds(item['initial_limit_seconds'], 'initial_limit_seconds', minimum=1),
        ))
    return program_id, planned


def register_agenda(db, body):
    program_id, planned = validate_agenda(body)
    previous = list_program_rounds(db, program_id)
    proposed = {item.round_id: item for item in planned}
    previous_config = [replace(item, opened=False) for item in previous]
    if previous_config != planned and load_program_total(db, program_id) is not None:
        return reject('program_closed')
    for item in previous:
        if item.opened and proposed.get(item.round_id) != replace(item, opened=False):
            return reject('opened_round_fixed', round_id=item.round_id)
    for item in planned:
        existing = read_round(db, item.round_id)
        if existing is not None and existing.program_id != program_id:
            return reject('round_id_in_use', round_id=item.round_id)
    if read_program(db, program_id) is None:
        create_program(db, program_id)
    if previous_config != planned:
        save_planned_rounds(db, program_id, planned)
    return {
        'status': 'ok', 'program_id': program_id,
        'rounds': [item.public() for item in list_program_rounds(db, program_id)],
    }

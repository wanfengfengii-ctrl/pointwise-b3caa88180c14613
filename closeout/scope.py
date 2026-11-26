from dataclasses import dataclass

from desk.requests import fields, text
from program.calendar import list_round_order, read_program
from program.rounds import read_round


@dataclass(frozen=True)
class CloseoutScope:
    program_id: str
    round_id: str | None


def resolve_closeout_scope(db, body, *, for_round):
    required = ('request_id', 'program_id', 'round_id') if for_round else ('request_id', 'program_id')
    fields(body, required)
    program_id = text(body['program_id'], 'program_id')
    round_id = text(body['round_id'], 'round_id') if for_round else None
    if read_program(db, program_id) is None:
        return None
    if for_round:
        item = read_round(db, round_id)
        if item is None or item.program_id != program_id:
            return None
    return CloseoutScope(program_id, round_id)


def list_required_rounds(db, scope):
    return list_round_order(db, scope.program_id)

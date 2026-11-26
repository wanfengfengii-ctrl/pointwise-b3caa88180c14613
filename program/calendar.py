from program.rounds import list_program_rounds


SCHEMA = '''
CREATE TABLE IF NOT EXISTS programs (program_id TEXT PRIMARY KEY);
'''


def read_program(db, program_id):
    row = db.execute('SELECT program_id FROM programs WHERE program_id = ?', (program_id,)).fetchone()
    return row['program_id'] if row else None


def create_program(db, program_id):
    db.execute('INSERT INTO programs (program_id) VALUES (?)', (program_id,))


def list_round_order(db, program_id):
    return [item.round_id for item in list_program_rounds(db, program_id)]

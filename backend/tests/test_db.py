from sqlalchemy import text

from app.db import add_missing_columns, get_engine, init_db

OLD_ROW = (
    "INSERT INTO evalresult (run_id, question_id, question, answerable, retrieved, latency_ms)"
    " VALUES ('r1', 'q1', 'Q?', 1, '[]', 0)"
)


def test_a_database_made_before_a_column_existed_gains_it_with_its_default() -> None:
    init_db()
    with get_engine().begin() as connection:
        connection.execute(text("ALTER TABLE evalresult DROP COLUMN wording"))
        connection.execute(text(OLD_ROW))

    add_missing_columns(get_engine())
    init_db()

    with get_engine().connect() as connection:
        wording = connection.execute(text("SELECT wording FROM evalresult")).scalar_one()
    assert wording == "document"

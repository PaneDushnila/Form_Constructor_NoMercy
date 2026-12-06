import json
from itertools import pairwise
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.db import Author, utc_now


# Check both the declared schema and the physical sort order in SQLite.
def test_upgrade_creates_schema(db_engine: Engine, migration_config: Config) -> None:
    schema = inspect(db_engine)
    assert set(schema.get_table_names()) == {
        "alembic_version",
        "authors",
        "author_sessions",
        "forms",
        "form_versions",
        "questions",
        "question_options",
        "submissions",
        "answers",
        "answer_options",
        "submission_idempotency",
    }
    assert schema.get_pk_constraint("answer_options")["constrained_columns"] == [
        "answer_id",
        "option_id",
    ]
    assert "respondent_token_hash" in {
        column["name"] for column in schema.get_columns("submissions")
    }
    for table in ("forms", "form_versions"):
        assert "one_response_per_browser" in {
            column["name"] for column in schema.get_columns(table)
        }
    command.check(migration_config)

    indexes = {
        "uq_authors_username": [("username", 0)],
        "ix_author_sessions_author_created": [
            ("author_id", 0),
            ("created_at", 0),
        ],
        "ix_author_sessions_expires": [("expires_at", 0)],
        "ix_forms_owner_updated_at_id": [("owner_id", 0), ("updated_at", 1), ("id", 1)],
        "ix_submissions_form_submitted_at_id": [
            ("form_id", 0),
            ("submitted_at", 1),
            ("id", 1),
        ],
        "ix_submissions_version_submitted_at_id": [
            ("form_version_id", 0),
            ("submitted_at", 1),
            ("id", 1),
        ],
        "uq_submissions_form_respondent": [
            ("form_id", 0),
            ("respondent_token_hash", 0),
        ],
        "ix_questions_version_position": [
            ("version_id", 0),
            ("position", 0),
        ],
        "ix_form_versions_form_version": [
            ("form_id", 0),
            ("version_number", 0),
        ],
        "ix_answers_question_id": [("question_id", 0)],
        "ix_answers_form_version_id": [("form_version_id", 0)],
        "ix_answer_options_option_id": [("option_id", 0)],
        "ix_submission_idempotency_created_at": [("created_at", 0)],
    }
    with db_engine.connect() as connection:
        for name, expected in indexes.items():
            rows = connection.exec_driver_sql(f"PRAGMA index_xinfo('{name}')")
            assert [(row[2], row[3]) for row in rows if row[5]] == expected


# A rolled-back database must remain usable by Alembic on the next upgrade.
def test_downgrade_and_reupgrade(db_engine: Engine, migration_config: Config) -> None:
    tables_before = inspect(db_engine).get_table_names()

    command.downgrade(migration_config, "base")
    assert inspect(db_engine).get_table_names() == ["alembic_version"]
    with db_engine.connect() as connection:
        assert (
            connection.exec_driver_sql(
                "SELECT version_num FROM alembic_version"
            ).first()
            is None
        )

    command.upgrade(migration_config, "head")
    assert inspect(db_engine).get_table_names() == tables_before


def test_legacy_published_flow_is_backfilled(
    db_engine: Engine, migration_config: Config
) -> None:
    command.downgrade(migration_config, "0006_form_flow")
    question_ids = [str(uuid4()) for _ in range(3)]
    legacy_flow = json.dumps(
        {"steps": [], "layout": {question_ids[0]: {"x": 120, "y": 90}}}
    )
    published_at = utc_now()
    with Session(db_engine) as session:
        author = Author(session_token_hash="b" * 64, session_expires_at=published_at)
        session.add(author)
        session.flush()
        form_id, version_id = str(uuid4()), str(uuid4())
        # Insert with the historical columns: current ORM models contain fields
        # introduced by migrations that this test has deliberately downgraded.
        session.execute(
            text(
                "INSERT INTO forms (id, owner_id, title, description, flow_json, "
                "status, collection_status, revision, slug, created_at, updated_at, "
                "published_at) VALUES (:id, :owner_id, :title, '', :flow_json, "
                "'published', 'open', 1, 'legacy-form', :now, :now, :now)"
            ),
            {
                "id": form_id,
                "owner_id": author.id,
                "title": "Legacy form",
                "flow_json": legacy_flow,
                "now": published_at,
            },
        )
        session.execute(
            text(
                "INSERT INTO form_versions (id, form_id, version_number, state, "
                "title, description, flow_json, created_at, published_at) "
                "VALUES (:id, :form_id, 1, 'published', 'Legacy form', '', "
                ":flow_json, :now, :now)"
            ),
            {
                "id": version_id,
                "form_id": form_id,
                "flow_json": legacy_flow,
                "now": published_at,
            },
        )
        for index, question_id in enumerate(question_ids):
            session.execute(
                text(
                    "INSERT INTO questions (id, form_id, version_id, type, title, "
                    "required, position) VALUES (:id, :form_id, :version_id, 'text', "
                    ":title, 1, :position)"
                ),
                {
                    "id": question_id,
                    "form_id": form_id,
                    "version_id": version_id,
                    "title": f"Question {index + 1}",
                    "position": index,
                },
            )
        session.commit()

    command.upgrade(migration_config, "head")
    with db_engine.connect() as connection:
        for table, row_id in (("forms", form_id), ("form_versions", version_id)):
            flow = json.loads(
                connection.exec_driver_sql(
                    f"SELECT flow_json FROM {table} WHERE id = ?", (row_id,)
                ).scalar_one()
            )
            assert flow["layout"] == {question_ids[0]: {"x": 120, "y": 90}}
            assert [
                (step["source"], step["default_target"]) for step in flow["steps"]
            ] == list(pairwise(question_ids))


def test_optional_limit_upgrade_preserves_tracked_forms(
    db_engine: Engine, migration_config: Config
) -> None:
    command.downgrade(migration_config, "0008_one_submission_per_browser")
    now = utc_now()
    tracked_form_id, version_id = str(uuid4()), str(uuid4())
    with Session(db_engine) as session:
        author = Author(session_token_hash="c" * 64, session_expires_at=now)
        session.add(author)
        session.flush()
        session.execute(
            text(
                "INSERT INTO forms (id, owner_id, title, description, status, "
                "collection_status, revision, slug, created_at, updated_at, published_at) "
                "VALUES (:id, :owner_id, 'Tracked', '', 'published', 'open', 1, "
                "'tracked-form', :now, :now, :now)"
            ),
            {"id": tracked_form_id, "owner_id": author.id, "now": now},
        )
        session.execute(
            text(
                "INSERT INTO form_versions (id, form_id, version_number, state, "
                "title, description, created_at, published_at) VALUES "
                "(:id, :form_id, 1, 'published', 'Tracked', '', :now, :now)"
            ),
            {"id": version_id, "form_id": tracked_form_id, "now": now},
        )
        session.execute(
            text(
                "INSERT INTO submissions (id, form_id, form_version_id, submitted_at, "
                "respondent_token_hash) VALUES (:id, :form_id, :version_id, :now, :hash)"
            ),
            {
                "id": str(uuid4()),
                "form_id": tracked_form_id,
                "version_id": version_id,
                "now": now,
                "hash": "d" * 64,
            },
        )
        session.commit()

    command.upgrade(migration_config, "head")
    with db_engine.connect() as connection:
        assert (
            connection.execute(
                text("SELECT one_response_per_browser FROM forms WHERE id = :id"),
                {"id": tracked_form_id},
            ).scalar_one()
            == 1
        )
        assert (
            connection.execute(
                text(
                    "SELECT one_response_per_browser FROM form_versions WHERE id = :id"
                ),
                {"id": version_id},
            ).scalar_one()
            == 1
        )

"""add form lifecycle state and immutable form versions

Revision ID: 0003_form_lifecycle_and_versions
Revises: 0002_strengthen_rating_bounds
Create Date: 2026-12-01
"""

from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "0003_form_lifecycle_and_versions"
down_revision = "0002_strengthen_rating_bounds"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add version snapshots and migrate existing forms to version one."""
    connection = op.get_bind()
    op.drop_index("ix_forms_owner_updated_at_id", table_name="forms")
    op.drop_index("ix_submissions_form_submitted_at_id", table_name="submissions")
    connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
    with op.batch_alter_table("forms", recreate="always") as batch_op:
        batch_op.add_column(
            sa.Column(
                "collection_status",
                sa.String(length=6),
                nullable=False,
                server_default="open",
            )
        )
        batch_op.add_column(
            sa.Column("archived_at", sa.String(length=27), nullable=True)
        )
        batch_op.create_check_constraint(
            "ck_forms_collection_status",
            "collection_status IN ('open', 'closed')",
        )
    connection.exec_driver_sql("PRAGMA foreign_keys=ON")

    op.create_table(
        "form_versions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("form_id", sa.String(length=36), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=9), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(length=27), nullable=False),
        sa.Column("published_at", sa.String(length=27), nullable=True),
        sa.CheckConstraint(
            "state IN ('draft', 'published')",
            name="ck_form_versions_state",
        ),
        sa.CheckConstraint(
            "version_number >= 1 AND typeof(version_number) = 'integer'",
            name="ck_form_versions_version_number",
        ),
        sa.ForeignKeyConstraint(
            ["form_id"],
            ["forms.id"],
            name="fk_form_versions_form_id_forms",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_form_versions"),
        sa.UniqueConstraint(
            "form_id", "version_number", name="uq_form_versions_form_version"
        ),
    )

    with op.batch_alter_table("questions", recreate="always") as batch_op:
        batch_op.add_column(
            sa.Column("version_id", sa.String(length=36), nullable=True)
        )
        batch_op.drop_constraint("uq_questions_form_position", type_="unique")
        batch_op.create_unique_constraint(
            "uq_questions_version_position", ["version_id", "position"]
        )
        batch_op.create_foreign_key(
            "fk_questions_version_id_form_versions",
            "form_versions",
            ["version_id"],
            ["id"],
            ondelete="RESTRICT",
        )

    with op.batch_alter_table("submissions", recreate="always") as batch_op:
        batch_op.add_column(
            sa.Column("form_version_id", sa.String(length=36), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_submissions_form_version_id_form_versions",
            "form_versions",
            ["form_version_id"],
            ["id"],
            ondelete="RESTRICT",
        )

    with op.batch_alter_table("answers", recreate="always") as batch_op:
        batch_op.add_column(
            sa.Column("form_version_id", sa.String(length=36), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_answers_form_version_id_form_versions",
            "form_versions",
            ["form_version_id"],
            ["id"],
            ondelete="RESTRICT",
        )

    connection = op.get_bind()
    forms = connection.execute(
        sa.text(
            "SELECT id, status, title, description, created_at, published_at "
            "FROM forms ORDER BY id"
        )
    ).mappings()
    for form in forms:
        version_id = str(uuid4())
        state = "published" if form["status"] == "published" else "draft"
        connection.execute(
            sa.text(
                "INSERT INTO form_versions "
                "(id, form_id, version_number, state, title, description, "
                "created_at, published_at) "
                "VALUES (:id, :form_id, 1, :state, :title, :description, "
                ":created_at, :published_at)"
            ),
            {
                "id": version_id,
                "form_id": form["id"],
                "state": state,
                "title": form["title"],
                "description": form["description"],
                "created_at": form["created_at"],
                "published_at": form["published_at"] if state == "published" else None,
            },
        )
        connection.execute(
            sa.text(
                "UPDATE questions SET version_id = :version_id WHERE form_id = :form_id"
            ),
            {"version_id": version_id, "form_id": form["id"]},
        )
        connection.execute(
            sa.text(
                "UPDATE submissions SET form_version_id = :version_id "
                "WHERE form_id = :form_id"
            ),
            {"version_id": version_id, "form_id": form["id"]},
        )
        connection.execute(
            sa.text(
                "UPDATE answers SET form_version_id = :version_id "
                "WHERE form_id = :form_id"
            ),
            {"version_id": version_id, "form_id": form["id"]},
        )

    connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
    with op.batch_alter_table("forms", recreate="always") as batch_op:
        batch_op.alter_column("collection_status", server_default=None)
    connection.exec_driver_sql("PRAGMA foreign_keys=ON")
    op.create_index(
        "ix_forms_owner_updated_at_id",
        "forms",
        ["owner_id", sa.text("updated_at DESC"), sa.text("id DESC")],
    )

    op.create_index(
        "uq_questions_legacy_form_position",
        "questions",
        ["form_id", "position"],
        unique=True,
        sqlite_where=sa.text("version_id IS NULL"),
    )
    op.create_index(
        "ix_questions_version_position",
        "questions",
        ["version_id", "position"],
    )
    op.create_index(
        "ix_form_versions_form_version",
        "form_versions",
        ["form_id", "version_number"],
    )
    op.create_index(
        "ix_submissions_form_submitted_at_id",
        "submissions",
        ["form_id", sa.text("submitted_at DESC"), sa.text("id DESC")],
    )
    op.create_index(
        "ix_submissions_version_submitted_at_id",
        "submissions",
        ["form_version_id", sa.text("submitted_at DESC"), sa.text("id DESC")],
    )
    op.create_index("ix_answers_form_version_id", "answers", ["form_version_id"])


def downgrade() -> None:
    """Remove lifecycle/version columns and snapshots."""
    op.drop_index("ix_answers_form_version_id", table_name="answers")
    op.drop_index("ix_submissions_version_submitted_at_id", table_name="submissions")
    op.drop_index("ix_form_versions_form_version", table_name="form_versions")
    op.drop_index("ix_questions_version_position", table_name="questions")
    op.drop_index("uq_questions_legacy_form_position", table_name="questions")

    with op.batch_alter_table("answers", recreate="always") as batch_op:
        batch_op.drop_constraint(
            "fk_answers_form_version_id_form_versions", type_="foreignkey"
        )
        batch_op.drop_column("form_version_id")

    with op.batch_alter_table("submissions", recreate="always") as batch_op:
        batch_op.drop_constraint(
            "fk_submissions_form_version_id_form_versions", type_="foreignkey"
        )
        batch_op.drop_column("form_version_id")

    with op.batch_alter_table("questions", recreate="always") as batch_op:
        batch_op.drop_constraint(
            "fk_questions_version_id_form_versions", type_="foreignkey"
        )
        batch_op.drop_constraint("uq_questions_version_position", type_="unique")
        batch_op.create_unique_constraint(
            "uq_questions_form_position", ["form_id", "position"]
        )
        batch_op.drop_column("version_id")

    op.drop_table("form_versions")

    connection = op.get_bind()
    connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
    with op.batch_alter_table("forms", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_forms_collection_status", type_="check")
        batch_op.drop_column("archived_at")
        batch_op.drop_column("collection_status")
    connection.exec_driver_sql("PRAGMA foreign_keys=ON")

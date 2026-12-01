"""add optional respondent names to submissions

Revision ID: 0005_submission_respondent_name
Revises: 0004_author_accounts_and_sessions
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_submission_respondent_name"
down_revision = "0004_author_accounts_and_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Store an optional display name supplied by the respondent."""
    # A previous interrupted SQLite batch migration may leave this helper table.
    # The original submissions table is preserved; only the incomplete copy is stale.
    op.execute(sa.text("DROP TABLE IF EXISTS _alembic_tmp_submissions"))
    op.drop_index(
        "ix_submissions_form_submitted_at_id",
        table_name="submissions",
        if_exists=True,
    )
    op.drop_index(
        "ix_submissions_version_submitted_at_id",
        table_name="submissions",
        if_exists=True,
    )
    connection = op.get_bind()
    connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
    with op.batch_alter_table("submissions", recreate="always") as batch_op:
        batch_op.add_column(
            sa.Column("respondent_name", sa.String(length=120), nullable=True)
        )
    connection.exec_driver_sql("PRAGMA foreign_keys=ON")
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


def downgrade() -> None:
    """Remove respondent names while preserving submissions."""
    op.execute(sa.text("DROP TABLE IF EXISTS _alembic_tmp_submissions"))
    op.drop_index(
        "ix_submissions_form_submitted_at_id",
        table_name="submissions",
        if_exists=True,
    )
    op.drop_index(
        "ix_submissions_version_submitted_at_id",
        table_name="submissions",
        if_exists=True,
    )
    connection = op.get_bind()
    connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
    with op.batch_alter_table("submissions", recreate="always") as batch_op:
        batch_op.drop_column("respondent_name")
    connection.exec_driver_sql("PRAGMA foreign_keys=ON")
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

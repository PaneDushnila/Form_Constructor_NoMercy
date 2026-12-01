"""add username accounts and revocable author sessions

Revision ID: 0004_author_accounts_and_sessions
Revises: 0003_form_lifecycle_and_versions
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_author_accounts_and_sessions"
down_revision = "0003_form_lifecycle_and_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add optional account fields without changing anonymous authors."""
    with op.batch_alter_table("authors", recreate="always") as batch_op:
        batch_op.add_column(
            sa.Column("session_revoked_at", sa.String(length=27), nullable=True)
        )
        batch_op.add_column(sa.Column("username", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("password_hash", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column("display_name", sa.String(length=80), nullable=True)
        )

    op.create_index("uq_authors_username", "authors", ["username"], unique=True)
    op.create_table(
        "author_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("author_id", sa.String(length=36), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.String(length=27), nullable=False),
        sa.Column("expires_at", sa.String(length=27), nullable=False),
        sa.Column("revoked_at", sa.String(length=27), nullable=True),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(
            ["author_id"],
            ["authors.id"],
            name="fk_author_sessions_author_id_authors",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_author_sessions"),
        sa.UniqueConstraint("token_hash", name="uq_author_sessions_token_hash"),
    )
    op.create_index(
        "ix_author_sessions_author_created",
        "author_sessions",
        ["author_id", "created_at"],
    )
    op.create_index("ix_author_sessions_expires", "author_sessions", ["expires_at"])


def downgrade() -> None:
    """Remove account sessions and optional account fields."""
    op.drop_index("ix_author_sessions_expires", table_name="author_sessions")
    op.drop_index("ix_author_sessions_author_created", table_name="author_sessions")
    op.drop_table("author_sessions")
    op.drop_index("uq_authors_username", table_name="authors")
    with op.batch_alter_table("authors", recreate="always") as batch_op:
        batch_op.drop_column("display_name")
        batch_op.drop_column("password_hash")
        batch_op.drop_column("username")
        batch_op.drop_column("session_revoked_at")

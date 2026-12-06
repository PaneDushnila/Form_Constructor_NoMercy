"""Limit new public responses to one per browser and form.

Revision ID: 0008_one_submission_per_browser
Revises: 0007_legacy_flow_backfill
"""

import sqlalchemy as sa
from alembic import op

revision = "0008_one_submission_per_browser"
down_revision = "0007_legacy_flow_backfill"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing responses have no browser identifier and remain valid.
    op.add_column(
        "submissions", sa.Column("respondent_token_hash", sa.String(64), nullable=True)
    )
    op.create_index(
        "uq_submissions_form_respondent",
        "submissions",
        ["form_id", "respondent_token_hash"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_submissions_form_respondent", table_name="submissions")
    op.drop_column("submissions", "respondent_token_hash")

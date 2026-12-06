"""Make the one-response limit an opt-in form setting.

Revision ID: 0009_optional_one_response_per_browser
Revises: 0008_one_submission_per_browser
"""

import sqlalchemy as sa
from alembic import op

revision = "0009_optional_one_response_per_browser"
down_revision = "0008_one_submission_per_browser"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing forms without tracked respondents remain repeatable.
    op.add_column(
        "forms",
        sa.Column(
            "one_response_per_browser",
            sa.Boolean(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "form_versions",
        sa.Column(
            "one_response_per_browser",
            sa.Boolean(),
            nullable=False,
            server_default="0",
        ),
    )
    # Preserve the behavior of any form that already received an answer while
    # the browser limit was unconditional in revision 0008.
    tracked_forms = (
        "SELECT DISTINCT form_id FROM submissions "
        "WHERE respondent_token_hash IS NOT NULL"
    )
    op.execute(
        sa.text(
            "UPDATE forms SET one_response_per_browser = 1 "
            f"WHERE id IN ({tracked_forms})"
        )
    )
    op.execute(
        sa.text(
            "UPDATE form_versions SET one_response_per_browser = 1 "
            f"WHERE form_id IN ({tracked_forms})"
        )
    )


def downgrade() -> None:
    op.drop_column("form_versions", "one_response_per_browser")
    op.drop_column("forms", "one_response_per_browser")

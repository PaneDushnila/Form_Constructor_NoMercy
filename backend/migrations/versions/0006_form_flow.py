"""Store conditional survey flow on forms and immutable versions.

Revision ID: 0006_form_flow
Revises: 0005_submission_respondent_name
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_form_flow"
down_revision = "0005_submission_respondent_name"
branch_labels = None
depends_on = None

DEFAULT_FLOW = '{"steps":[],"layout":{}}'


def upgrade() -> None:
    op.add_column(
        "forms",
        sa.Column("flow_json", sa.Text(), nullable=False, server_default=DEFAULT_FLOW),
    )
    op.add_column(
        "form_versions",
        sa.Column("flow_json", sa.Text(), nullable=False, server_default=DEFAULT_FLOW),
    )


def downgrade() -> None:
    op.drop_column("form_versions", "flow_json")
    op.drop_column("forms", "flow_json")

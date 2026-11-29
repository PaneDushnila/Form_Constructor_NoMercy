"""strengthen rating bounds

Revision ID: 0002_strengthen_rating_bounds
Revises: 0001_initial_schema
Create Date: 2026-11-29
"""

from alembic import op

revision = "0002_strengthen_rating_bounds"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


_RATING_CHECK = (
    "(type = 'rating' AND typeof(rating_min) = 'integer' "
    "AND typeof(rating_max) = 'integer' AND rating_min >= 0 "
    "AND rating_min < rating_max AND rating_max <= 10) "
    "OR (type <> 'rating' AND rating_min IS NULL AND rating_max IS NULL)"
)
_OLD_RATING_CHECK = (
    "(type = 'rating' AND typeof(rating_min) = 'integer' "
    "AND typeof(rating_max) = 'integer' AND rating_min <= rating_max) "
    "OR (type <> 'rating' AND rating_min IS NULL AND rating_max IS NULL)"
)


def upgrade() -> None:
    """Replace the rating check with the API's supported range."""
    with op.batch_alter_table("questions", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_questions_rating_bounds", type_="check")
        batch_op.create_check_constraint("ck_questions_rating_bounds", _RATING_CHECK)


def downgrade() -> None:
    """Restore the original non-negative/unbounded rating check."""
    with op.batch_alter_table("questions", recreate="always") as batch_op:
        batch_op.drop_constraint("ck_questions_rating_bounds", type_="check")
        batch_op.create_check_constraint(
            "ck_questions_rating_bounds", _OLD_RATING_CHECK
        )

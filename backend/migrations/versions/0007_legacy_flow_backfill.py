"""Preserve sequential paths in forms created before explicit graph transitions.

Revision ID: 0007_legacy_flow_backfill
Revises: 0006_form_flow
"""

import json
from itertools import pairwise

import sqlalchemy as sa
from alembic import op

revision = "0007_legacy_flow_backfill"
down_revision = "0006_form_flow"
branch_labels = None
depends_on = None


def _sequential_json(value: str, question_ids: list[str]) -> str | None:
    flow = json.loads(value)
    if flow["steps"] or len(question_ids) < 2:
        return None
    flow["steps"] = [
        {"source": source, "default_target": target, "rules": []}
        for source, target in pairwise(question_ids)
    ]
    return json.dumps(flow, ensure_ascii=False, separators=(",", ":"))


def upgrade() -> None:
    connection = op.get_bind()
    versions = (
        connection.execute(
            sa.text(
                "SELECT id, form_id, state, version_number, flow_json "
                "FROM form_versions ORDER BY version_number"
            )
        )
        .mappings()
        .all()
    )
    version_flows: dict[str, str] = {}
    for version in versions:
        question_ids = (
            connection.execute(
                sa.text(
                    "SELECT id FROM questions WHERE version_id = :version_id "
                    "ORDER BY position, id"
                ),
                {"version_id": version["id"]},
            )
            .scalars()
            .all()
        )
        new_flow = _sequential_json(version["flow_json"], question_ids)
        version_flows[version["id"]] = new_flow or version["flow_json"]
        if new_flow is not None:
            connection.execute(
                sa.text("UPDATE form_versions SET flow_json = :flow WHERE id = :id"),
                {"flow": new_flow, "id": version["id"]},
            )

    forms = (
        connection.execute(sa.text("SELECT id, status, flow_json FROM forms"))
        .mappings()
        .all()
    )
    for form in forms:
        if json.loads(form["flow_json"])["steps"]:
            continue
        state = "published" if form["status"] == "published" else "draft"
        relevant = [
            version
            for version in versions
            if version["form_id"] == form["id"] and version["state"] == state
        ]
        if relevant:
            latest = max(relevant, key=lambda version: version["version_number"])
            new_flow = version_flows[latest["id"]]
        else:
            question_ids = (
                connection.execute(
                    sa.text(
                        "SELECT id FROM questions WHERE form_id = :form_id "
                        "AND version_id IS NULL ORDER BY position, id"
                    ),
                    {"form_id": form["id"]},
                )
                .scalars()
                .all()
            )
            new_flow = _sequential_json(form["flow_json"], question_ids)
        if new_flow is not None and json.loads(new_flow)["steps"]:
            connection.execute(
                sa.text("UPDATE forms SET flow_json = :flow WHERE id = :id"),
                {"flow": new_flow, "id": form["id"]},
            )


def downgrade() -> None:
    # The explicit paths may have been edited after upgrading; removing them is unsafe.
    pass

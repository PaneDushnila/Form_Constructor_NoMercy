from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID, uuid4

from app.schemas.flow import FlowRule, FormFlow


class OptionLike(Protocol):
    id: str | UUID


class QuestionLike(Protocol):
    id: str | UUID
    type: str
    options: Sequence[OptionLike]
    rating_min: int | None
    rating_max: int | None


def load_flow(value: str) -> FormFlow:
    return FormFlow.model_validate_json(value)


def flow_problems(
    flow: FormFlow,
    questions: Sequence[QuestionLike],
    *,
    require_reachable: bool = False,
) -> list[dict[str, str]]:
    problems: list[dict[str, str]] = []
    positions = {str(question.id): index for index, question in enumerate(questions)}
    sources: set[str] = set()
    rule_ids: set[str] = set()
    for index, step in enumerate(flow.steps):
        source_id = str(step.source)
        source_position = positions.get(source_id)
        if source_position is None or source_id in sources:
            problems.append(
                {"path": f"flow.steps.{index}.source", "code": "invalid_source"}
            )
            continue
        sources.add(source_id)
        question = questions[source_position]
        targets = [(f"flow.steps.{index}.default_target", step.default_target)]
        targets.extend(
            (f"flow.steps.{index}.rules.{rule_index}.target", rule.target)
            for rule_index, rule in enumerate(step.rules)
        )
        for path, target in targets:
            if (
                target is not None
                and target != "end"
                and positions.get(str(target), -1) <= source_position
            ):
                problems.append({"path": path, "code": "target_must_follow_source"})
        conditions: set[tuple[str, str]] = set()
        for rule_index, rule in enumerate(step.rules):
            prefix = f"flow.steps.{index}.rules.{rule_index}"
            if str(rule.id) in rule_ids:
                problems.append({"path": f"{prefix}.id", "code": "duplicate_rule_id"})
            rule_ids.add(str(rule.id))
            condition = (
                (rule.kind, str(rule.option_id))
                if rule.kind == "option"
                else (rule.kind, str(rule.rating_value))
            )
            if condition in conditions:
                problems.append({"path": prefix, "code": "duplicate_condition"})
            conditions.add(condition)
            if rule.kind == "option":
                option_ids = {str(option.id) for option in question.options}
                if (
                    question.type not in {"single_choice", "multiple_choice"}
                    or str(rule.option_id) not in option_ids
                ):
                    problems.append(
                        {"path": prefix, "code": "invalid_option_condition"}
                    )
            elif (
                question.type != "rating"
                or question.rating_min is None
                or question.rating_max is None
                or rule.rating_value is None
                or not question.rating_min <= rule.rating_value <= question.rating_max
            ):
                problems.append({"path": prefix, "code": "invalid_rating_condition"})
    for question_id in flow.layout:
        if str(question_id) not in positions:
            problems.append({"path": "flow.layout", "code": "unknown_question"})
    if not require_reachable or not questions or problems:
        return problems

    reachable: set[str] = set()
    stack = [str(questions[0].id)]
    steps = {str(step.source): step for step in flow.steps}
    while stack:
        question_id = stack.pop()
        if question_id in reachable:
            continue
        reachable.add(question_id)
        position = positions[question_id]
        step = steps.get(question_id)
        default = step.default_target if step else None
        if default is None and position + 1 < len(questions):
            stack.append(str(questions[position + 1].id))
        elif default is not None and default != "end":
            stack.append(str(default))
        if step:
            stack.extend(
                str(rule.target) for rule in step.rules if rule.target != "end"
            )
    if len(reachable) != len(questions):
        problems.append({"path": "flow", "code": "unreachable_question"})
    return problems


def next_question_id(
    flow: FormFlow,
    questions: Sequence[QuestionLike],
    source_id: str,
    option_ids: set[str] | None = None,
    rating_value: int | None = None,
) -> str | None:
    positions = {str(question.id): index for index, question in enumerate(questions)}
    position = positions[source_id]
    step = next((item for item in flow.steps if str(item.source) == source_id), None)
    if step:
        for rule in step.rules:
            if _matches(rule, option_ids, rating_value):
                return None if rule.target == "end" else str(rule.target)
        if step.default_target is not None:
            return None if step.default_target == "end" else str(step.default_target)
    return str(questions[position + 1].id) if position + 1 < len(questions) else None


def _matches(
    rule: FlowRule, option_ids: set[str] | None, rating_value: int | None
) -> bool:
    if rule.kind == "option":
        return option_ids is not None and str(rule.option_id) in option_ids
    if rating_value is None or rule.rating_value is None:
        return False
    if rule.kind == "rating_eq":
        return rating_value == rule.rating_value
    if rule.kind == "rating_gte":
        return rating_value >= rule.rating_value
    return rating_value <= rule.rating_value


def remap_flow(
    flow: FormFlow, question_ids: dict[str, str], option_ids: dict[str, str]
) -> FormFlow:
    data = flow.model_dump(mode="json")
    for step in data["steps"]:
        step["source"] = question_ids[step["source"]]
        if step["default_target"] not in (None, "end"):
            step["default_target"] = question_ids[step["default_target"]]
        for rule in step["rules"]:
            rule["id"] = str(uuid4())
            if rule["target"] != "end":
                rule["target"] = question_ids[rule["target"]]
            if rule["option_id"] is not None:
                rule["option_id"] = option_ids[rule["option_id"]]
    data["layout"] = {
        question_ids[question_id]: position
        for question_id, position in data["layout"].items()
    }
    return FormFlow.model_validate(data)

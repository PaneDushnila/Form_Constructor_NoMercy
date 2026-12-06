from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient

from app.schemas.flow import FormFlow
from app.services.flow import next_question_id

ORIGIN = {"Origin": "http://testserver"}


def test_multiple_choice_uses_first_matching_rule() -> None:
    question_ids = [str(uuid4()) for _ in range(3)]
    option_ids = [str(uuid4()) for _ in range(2)]
    questions = [
        SimpleNamespace(
            id=question_id,
            type="multiple_choice" if index == 0 else "text",
            options=[SimpleNamespace(id=option_id) for option_id in option_ids]
            if index == 0
            else [],
            rating_min=None,
            rating_max=None,
        )
        for index, question_id in enumerate(question_ids)
    ]
    flow = FormFlow.model_validate(
        {
            "steps": [
                {
                    "source": question_ids[0],
                    "default_target": "end",
                    "rules": [
                        {
                            "id": str(uuid4()),
                            "kind": "option",
                            "option_id": option_ids[0],
                            "target": question_ids[1],
                        },
                        {
                            "id": str(uuid4()),
                            "kind": "option",
                            "option_id": option_ids[1],
                            "target": question_ids[2],
                        },
                    ],
                }
            ]
        }
    )
    assert (
        next_question_id(flow, questions, question_ids[0], set(option_ids))
        == question_ids[1]
    )
    assert (
        next_question_id(flow, questions, question_ids[0], {option_ids[1]})
        == question_ids[2]
    )
    assert next_question_id(flow, questions, question_ids[0], set()) is None


def _create_flow_form(client: TestClient) -> tuple[dict, list[dict], str]:
    question_ids = [str(uuid4()) for _ in range(4)]
    option_ids = [str(uuid4()) for _ in range(2)]
    questions = [
        {
            "id": question_ids[0],
            "type": "single_choice",
            "title": "Нужна консультация?",
            "required": True,
            "options": [
                {"id": option_ids[0], "label": "Да"},
                {"id": option_ids[1], "label": "Нет"},
            ],
        },
        {
            "id": question_ids[1],
            "type": "text",
            "title": "Опишите задачу",
            "required": True,
        },
        {
            "id": question_ids[2],
            "type": "rating",
            "title": "Оцените сервис",
            "required": True,
            "rating_min": 0,
            "rating_max": 5,
        },
        {
            "id": question_ids[3],
            "type": "text",
            "title": "Комментарий",
            "required": True,
        },
    ]
    flow = {
        "steps": [
            {
                "source": question_ids[0],
                "default_target": question_ids[2],
                "rules": [
                    {
                        "id": str(uuid4()),
                        "kind": "option",
                        "option_id": option_ids[0],
                        "target": question_ids[1],
                    }
                ],
            },
            {"source": question_ids[1], "default_target": question_ids[3]},
            {
                "source": question_ids[2],
                "rules": [
                    {
                        "id": str(uuid4()),
                        "kind": "rating_gte",
                        "rating_value": 4,
                        "target": "end",
                    }
                ],
            },
        ],
        "layout": {question_ids[0]: {"x": 120, "y": 90}},
    }
    created = client.post(
        "/api/v1/forms", headers=ORIGIN, json={"title": "Граф опроса"}
    )
    assert created.status_code == 201
    saved = client.put(
        f"/api/v1/forms/{created.json()['id']}",
        headers=ORIGIN,
        json={
            "revision": created.json()["revision"],
            "title": "Граф опроса",
            "questions": questions,
            "flow": flow,
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["flow"]["steps"][0]["rules"][0]["option_id"] == option_ids[0]
    return saved.json(), questions, option_ids[0]


def _publish(client: TestClient, form: dict) -> dict:
    result = client.post(
        f"/api/v1/forms/{form['id']}/publish",
        headers=ORIGIN,
        json={"revision": form["revision"]},
    )
    assert result.status_code == 200, result.text
    return result.json()


def _submit(client: TestClient, slug: str, answers: list[dict]) -> object:
    return client.post(
        f"/api/v1/public/forms/{slug}/submissions",
        headers={"Idempotency-Key": str(uuid4())},
        json={"answers": answers},
    )


def test_branching_validates_only_visited_questions_and_rejects_hidden_answers(
    api_client: TestClient,
) -> None:
    form, questions, yes_option = _create_flow_form(api_client)
    published = _publish(api_client, form)
    public = api_client.get(f"/api/v1/public/forms/{published['slug']}")
    assert public.status_code == 200
    assert FormFlow.model_validate(public.json()["flow"]) == FormFlow.model_validate(
        form["flow"]
    )

    choose_yes = {"question_id": questions[0]["id"], "option_ids": [yes_option]}
    choose_no = {
        "question_id": questions[0]["id"],
        "option_ids": [questions[0]["options"][1]["id"]],
    }
    yes_path = _submit(
        api_client,
        published["slug"],
        [
            choose_yes,
            {"question_id": questions[1]["id"], "text_value": "Помогите"},
            {"question_id": questions[3]["id"], "text_value": "Спасибо"},
        ],
    )
    assert yes_path.status_code == 201, yes_path.text

    no_high_rating = _submit(
        api_client,
        published["slug"],
        [choose_no, {"question_id": questions[2]["id"], "rating_value": 5}],
    )
    assert no_high_rating.status_code == 201, no_high_rating.text

    missing_on_path = _submit(api_client, published["slug"], [choose_no])
    assert missing_on_path.status_code == 422
    assert {
        "path": "answers",
        "code": f"required_question:{questions[2]['id']}",
    } in missing_on_path.json()["error"]["details"]

    hidden_answer = _submit(
        api_client,
        published["slug"],
        [
            choose_no,
            {"question_id": questions[2]["id"], "rating_value": 5},
            {"question_id": questions[1]["id"], "text_value": "Скрытый ответ"},
        ],
    )
    assert hidden_answer.status_code == 422
    assert {"path": "answers", "code": "unreachable_question"} in hidden_answer.json()[
        "error"
    ]["details"]


def test_flow_is_remapped_when_a_new_version_copies_questions(
    api_client: TestClient,
) -> None:
    form, questions, old_option = _create_flow_form(api_client)
    _publish(api_client, form)
    draft = api_client.post(
        f"/api/v1/forms/{form['id']}/versions/draft", headers=ORIGIN
    )
    assert draft.status_code == 200, draft.text
    copied = draft.json()
    copied_questions = copied["questions"]
    assert all(
        old["id"] != new["id"]
        for old, new in zip(questions, copied_questions, strict=True)
    )
    rule = copied["flow"]["steps"][0]["rules"][0]
    assert rule["option_id"] == copied_questions[0]["options"][0]["id"]
    assert rule["option_id"] != old_option
    assert copied["flow"]["steps"][0]["source"] == copied_questions[0]["id"]
    assert copied["flow"]["steps"][0]["default_target"] == copied_questions[2]["id"]
    assert list(copied["flow"]["layout"]) == [copied_questions[0]["id"]]
    published = api_client.post(
        f"/api/v1/forms/{form['id']}/versions/{copied['editing_version_id']}/publish",
        headers=ORIGIN,
        json={"revision": copied["revision"]},
    )
    assert published.status_code == 200, published.text
    public = api_client.get(f"/api/v1/public/forms/{published.json()['slug']}").json()
    assert FormFlow.model_validate(public["flow"]) == FormFlow.model_validate(
        copied["flow"]
    )
    versions = api_client.get(f"/api/v1/forms/{form['id']}/versions").json()["items"]
    assert versions[-1]["flow"] == form["flow"]


def test_backward_and_unreachable_transitions_are_rejected(
    api_client: TestClient,
) -> None:
    form, questions, _ = _create_flow_form(api_client)
    backward = {
        "steps": [{"source": questions[2]["id"], "default_target": questions[0]["id"]}]
    }
    rejected = api_client.put(
        f"/api/v1/forms/{form['id']}",
        headers=ORIGIN,
        json={
            "revision": form["revision"],
            "title": form["title"],
            "questions": questions,
            "flow": backward,
        },
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "invalid_flow"

    unreachable = {"steps": [{"source": questions[0]["id"], "default_target": "end"}]}
    saved = api_client.put(
        f"/api/v1/forms/{form['id']}",
        headers=ORIGIN,
        json={
            "revision": form["revision"],
            "title": form["title"],
            "questions": questions,
            "flow": unreachable,
        },
    )
    assert saved.status_code == 200, saved.text
    unpublished = api_client.post(
        f"/api/v1/forms/{form['id']}/publish",
        headers=ORIGIN,
        json={"revision": saved.json()["revision"]},
    )
    assert unpublished.status_code == 422
    assert {"path": "flow", "code": "unreachable_question"} in unpublished.json()[
        "error"
    ]["details"]


def test_explicit_empty_flow_does_not_add_implicit_transitions(
    api_client: TestClient,
) -> None:
    created = api_client.post(
        "/api/v1/forms", headers=ORIGIN, json={"title": "Explicit graph"}
    )
    assert created.status_code == 201
    saved = api_client.put(
        f"/api/v1/forms/{created.json()['id']}",
        headers=ORIGIN,
        json={
            "revision": created.json()["revision"],
            "title": "Explicit graph",
            "questions": [
                {"id": str(uuid4()), "type": "text", "title": "First"},
                {"id": str(uuid4()), "type": "text", "title": "Second"},
            ],
            "flow": {"steps": [], "layout": {}},
        },
    )
    assert saved.status_code == 200
    assert saved.json()["flow"] == {"steps": [], "layout": {}}
    published = api_client.post(
        f"/api/v1/forms/{created.json()['id']}/publish",
        headers=ORIGIN,
        json={"revision": saved.json()["revision"]},
    )
    assert published.status_code == 422
    assert {"path": "flow", "code": "unreachable_question"} in published.json()[
        "error"
    ]["details"]

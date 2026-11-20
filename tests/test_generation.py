import asyncio
import json
from unittest.mock import Mock

import httpx
import pytest

from app import api_routes
from app import llm_service
from app.llm_service import (
    InvalidModelResponse,
    MAX_ATTEMPTS,
    NUM_PREDICT,
    OllamaConnectionError,
    OllamaRequestError,
    OllamaTimeoutError,
    generate_structured_response,
)
from app.main import app
from app.schemas import InputType, QuestionSet


def post_json(path: str, payload: dict) -> httpx.Response:
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as client:
            return await client.post(path, json=payload)

    return asyncio.run(send_request())


def valid_questions() -> dict:
    questions = []
    categories = ["Technical"] * 4 + ["Behavioral"] * 3 + ["Situational"] * 3
    for index, category in enumerate(categories):
        questions.append(
            {
                "question": f"How would you approach example {index}?",
                "category": category,
                "difficulty": "Medium",
                "relevant_skill": "Problem solving",
                "reasoning": "This evaluates a skill from the source material.",
                "expected_answer_topics": ["Approach", "Tradeoffs"],
            }
        )
    return {"questions": questions}


def ollama_response(data: dict) -> Mock:
    response = Mock()
    response.ok = True
    response.status_code = 200
    response.json.return_value = data
    response.text = json.dumps(data)
    return response


def question_payload(categories: list[str]) -> dict:
    payload = valid_questions()
    for question, category in zip(payload["questions"], categories):
        question["category"] = category
    return payload


def test_question_set_requires_ten_questions_and_balanced_categories() -> None:
    question_set = QuestionSet.model_validate(valid_questions())
    assert len(question_set.questions) == 10

    unbalanced = valid_questions()
    unbalanced["questions"][0]["category"] = "Behavioral"
    with pytest.raises(ValueError, match="exactly 4 Technical"):
        QuestionSet.model_validate(unbalanced)


def test_generation_endpoint_returns_structured_questions(monkeypatch) -> None:
    generated = QuestionSet.model_validate(valid_questions())
    generator = Mock(return_value=generated)
    monkeypatch.setattr(api_routes, "generate_questions", generator)
    monkeypatch.setattr(
        api_routes,
        "persist_generated_interview",
        Mock(return_value=(None, [None] * len(generated.questions))),
    )

    response = post_json(
        "/api/generate",
        {"input_type": "resume", "content": "Python engineer with API experience."},
    )

    assert response.status_code == 200
    assert response.json() == generated.model_dump(mode="json")
    generator.assert_called_once_with(InputType.RESUME, "Python engineer with API experience.")


def test_generation_endpoint_rejects_empty_content() -> None:
    response = post_json(
        "/api/generate", {"input_type": "resume", "content": "  "}
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    ("error", "status_code"),
    [
        (OllamaConnectionError("Ollama unavailable"), 503),
        (OllamaTimeoutError("Ollama timed out"), 504),
        (OllamaRequestError("Ollama returned HTTP 400"), 502),
        (InvalidModelResponse("Invalid model response"), 502),
    ],
)
def test_generation_endpoint_surfaces_generation_errors(
    monkeypatch, error: Exception, status_code: int
) -> None:
    monkeypatch.setattr(api_routes, "generate_questions", Mock(side_effect=error))

    response = post_json(
        "/api/generate",
        {"input_type": "job_description", "content": "A software engineering role."},
    )

    assert response.status_code == status_code
    assert error.args[0] in response.json()["detail"]


def test_ollama_service_uses_local_model_and_validates_json(monkeypatch) -> None:
    fake_response = ollama_response({"response": json.dumps(valid_questions())})
    monkeypatch.setattr(llm_service.requests, "post", Mock(return_value=fake_response))

    result = generate_structured_response("Generate questions.")

    assert len(result.questions) == 10
    request = llm_service.requests.post.call_args
    assert request.args[0] == "http://localhost:11434/api/generate"
    assert request.kwargs["json"]["model"] == "qwen3:8b"
    assert request.kwargs["json"]["stream"] is False
    assert request.kwargs["json"]["think"] is False
    assert request.kwargs["json"]["format"] == QuestionSet.model_json_schema()
    assert request.kwargs["timeout"] == (10, 600)
    assert request.kwargs["json"]["options"]["num_predict"] == NUM_PREDICT
    assert NUM_PREDICT == 4096


def test_ollama_service_ignores_optional_thinking_field_and_tags(monkeypatch) -> None:
    fake_response = ollama_response(
        {
            "thinking": "This private reasoning must not become a question.",
            "response": f"<think>Private reasoning</think>{json.dumps(valid_questions())}",
        }
    )
    monkeypatch.setattr(llm_service.requests, "post", Mock(return_value=fake_response))

    result = generate_structured_response("Generate questions.")

    assert len(result.questions) == 10
    assert "Private reasoning" not in result.model_dump_json()


def test_ollama_service_rejects_invalid_model_output(monkeypatch) -> None:
    fake_response = ollama_response({"response": "not valid json"})
    monkeypatch.setattr(llm_service.requests, "post", Mock(return_value=fake_response))

    with pytest.raises(InvalidModelResponse, match="did not match"):
        generate_structured_response("Generate questions.")


def test_ollama_service_reports_connection_errors(monkeypatch) -> None:
    post = Mock(
        side_effect=llm_service.requests.ConnectionError("connection refused")
    )
    monkeypatch.setattr(
        llm_service.requests,
        "post",
        post,
    )

    with pytest.raises(OllamaConnectionError, match="Could not connect to Ollama"):
        generate_structured_response("Generate questions.")
    post.assert_called_once()


def test_ollama_service_does_not_retry_timeouts(monkeypatch) -> None:
    post = Mock(side_effect=llm_service.requests.Timeout("request timed out"))
    monkeypatch.setattr(llm_service.requests, "post", post)

    with pytest.raises(OllamaTimeoutError):
        generate_structured_response("Generate questions.")
    post.assert_called_once()


def test_ollama_service_retries_truncated_output(monkeypatch, caplog) -> None:
    truncated = ollama_response(
        {"done_reason": "length", "response": '{"questions":[{"question":"cut'}
    )
    post = Mock(return_value=truncated)
    monkeypatch.setattr(llm_service.requests, "post", post)

    with pytest.raises(InvalidModelResponse, match="Output truncated"):
        generate_structured_response("Generate questions.")

    assert post.call_count == MAX_ATTEMPTS
    assert "done_reason='length'" in caplog.text
    assert '{"questions"' in caplog.text


def test_ollama_service_retries_wrong_split_then_returns_valid_questions(
    monkeypatch,
) -> None:
    wrong_split = question_payload(
        ["Technical"] * 5 + ["Behavioral"] * 2 + ["Situational"] * 3
    )
    post = Mock(
        side_effect=[
            ollama_response({"response": json.dumps(wrong_split)}),
            ollama_response({"response": json.dumps(valid_questions())}),
        ]
    )
    monkeypatch.setattr(llm_service.requests, "post", post)

    result = generate_structured_response("Generate questions.")

    assert len(result.questions) == 10
    assert post.call_count == 2


def test_ollama_service_retries_missing_category_without_defaulting(monkeypatch) -> None:
    missing_category = valid_questions()
    del missing_category["questions"][0]["category"]
    response = ollama_response({"response": json.dumps(missing_category)})
    post = Mock(return_value=response)
    monkeypatch.setattr(llm_service.requests, "post", post)

    with pytest.raises(InvalidModelResponse, match="Last failure"):
        generate_structured_response("Generate questions.")

    assert post.call_count == MAX_ATTEMPTS


def test_ollama_service_fails_after_all_wrong_split_attempts(monkeypatch) -> None:
    wrong_split = question_payload(
        ["Technical"] * 5 + ["Behavioral"] * 2 + ["Situational"] * 3
    )
    post = Mock(
        return_value=ollama_response({"response": json.dumps(wrong_split)})
    )
    monkeypatch.setattr(llm_service.requests, "post", post)

    with pytest.raises(InvalidModelResponse, match="after 3 attempts"):
        generate_structured_response("Generate questions.")

    assert post.call_count == MAX_ATTEMPTS
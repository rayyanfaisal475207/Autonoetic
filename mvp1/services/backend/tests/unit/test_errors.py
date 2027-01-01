"""Consumer tests: the API returns errors in the shared ProblemDetails contract."""

from autonoetic_contracts.errors import PROBLEM_CONTENT_TYPE, ErrorCode, ProblemDetails
from fastapi import FastAPI
from fastapi.testclient import TestClient

from autonoetic.api.app import create_app
from autonoetic.api.errors import ProblemError


def _app() -> FastAPI:
    app = create_app()

    @app.get("/api/v1/_test/items/{item_id}")
    def item(item_id: int) -> dict[str, int]:
        if item_id == 7:
            raise ProblemError(415, ErrorCode.OCR_NOT_ENABLED, "scanned files need OCR")
        if item_id == 9:
            raise RuntimeError("secret internal detail")
        return {"item_id": item_id}

    return app


def _problem(response_body: dict[str, object]) -> ProblemDetails:
    return ProblemDetails.model_validate(response_body)


def test_unknown_route_returns_problem_404() -> None:
    response = TestClient(_app()).get("/api/v1/does-not-exist")
    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM_CONTENT_TYPE
    problem = _problem(response.json())
    assert problem.code is ErrorCode.NOT_FOUND
    assert problem.retryable is False


def test_validation_error_returns_problem_422() -> None:
    response = TestClient(_app()).get("/api/v1/_test/items/not-a-number")
    assert response.status_code == 422
    problem = _problem(response.json())
    assert problem.code is ErrorCode.VALIDATION_FAILED
    assert problem.detail is not None
    # The field in the user's terms, in a sentence that says what to do next (QUAL-09).
    assert (
        problem.detail == "Some of what you entered isn't valid (item id). Check it and try again."
    )


def test_route_can_raise_a_specific_problem_code() -> None:
    response = TestClient(_app()).get("/api/v1/_test/items/7")
    assert response.status_code == 415
    assert _problem(response.json()).code is ErrorCode.OCR_NOT_ENABLED


def test_unexpected_error_hides_internal_detail() -> None:
    client = TestClient(_app(), raise_server_exceptions=False)
    response = client.get("/api/v1/_test/items/9")
    assert response.status_code == 500
    assert "secret" not in response.text
    assert _problem(response.json()).code is ErrorCode.INTERNAL_ERROR


def test_method_not_allowed_is_reported_as_not_found() -> None:
    response = TestClient(_app()).post("/api/v1/health")
    assert response.status_code == 404

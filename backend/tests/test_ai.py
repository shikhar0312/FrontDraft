import json

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from openai import OpenAI

from backend.frontdraft import ai
from backend.frontdraft import app as api
from backend.frontdraft.projects import SAMPLE
from backend.frontdraft.spec import PageSpec


@pytest.fixture
def spec():
    return PageSpec.model_validate_json((SAMPLE / "page.json").read_text())


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setitem(api.app.dependency_overrides, api.database, lambda: object())
    return TestClient(api.app)


def mock_openai(monkeypatch, result):
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={
            "id": "resp_test", "object": "response", "created_at": 0, "model": "test-model",
            "status": "completed", "output": [{
                "id": "msg_test", "type": "message", "status": "completed", "role": "assistant",
                "content": [{"type": "output_text", "text": json.dumps(result), "annotations": []}],
            }],
        })

    def client(**settings):
        return OpenAI(**settings, http_client=httpx.Client(transport=httpx.MockTransport(handler)))

    monkeypatch.setenv("FRONTDRAFT_AI_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    monkeypatch.setattr(ai, "OpenAI", client)
    return requests


def test_screenshot_route_uses_structured_vision_and_local_reference(monkeypatch, client, spec):
    page = spec.model_dump()
    page["sections"][1]["image"] = None
    requests = mock_openai(monkeypatch, {"status": "mapped", "page": page, "message": "Mapped"})
    saved = []
    monkeypatch.setattr(api, "create_project", lambda *args: saved.append(args) or {"name": args[1].title})
    response = client.post(
        "/api/import/screenshot", content=(SAMPLE / "cabin.png").read_bytes(),
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 201
    assert response.json()["name"] == spec.title
    _, validated, source, [(asset_id, image)], reference = saved[0]
    assert not validated.asset_ids and source == "screenshot"
    assert asset_id == reference and image.width == 1000
    assert requests[0]["input"][0]["content"][1]["image_url"].startswith("data:image/png;base64,")
    format = requests[0]["text"]["format"]
    assert format["strict"]
    assert '"default"' not in json.dumps(format["schema"])
    assert '"const"' not in json.dumps(format["schema"])
    assert "anyOf" in format["schema"]["$defs"]["WirePage"]["properties"]["sections"]["items"]


@pytest.mark.parametrize(("data", "media_type", "status"), [
    (b"invalid", "image/png", 422),
    (b"x" * (8 * 1024 * 1024 + 1), "image/png", 413),
])
def test_screenshot_does_not_call_model_for_bad_upload(monkeypatch, client, data, media_type, status):
    def unexpected(*args):
        pytest.fail("Invalid upload reached the model")

    monkeypatch.setattr(ai, "import_page", unexpected)
    assert client.post("/api/import/screenshot", content=data, headers={"Content-Type": media_type}).status_code == status


def test_invalid_model_page_does_not_create_project(monkeypatch, client):
    mock_openai(monkeypatch, {"status": "mapped", "page": {"title": "Missing sections"}, "message": "Mapped"})
    response = client.post(
        "/api/import/screenshot", content=(SAMPLE / "cabin.png").read_bytes(),
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 422


def test_prompt_is_section_local_and_can_report_unsupported(monkeypatch, spec):
    hero = spec.sections[1]
    updated = hero.model_dump() | {"mobile_order": "image-first"}
    requests = mock_openai(monkeypatch, {"status": "updated", "section": updated, "message": "Updated"})
    result = ai.edit_section(hero, "Put the photo first on mobile")
    assert result.model_dump() == updated
    assert "Feature grid" not in requests[0]["input"][0]["content"][0]["text"]

    mock_openai(monkeypatch, {"status": "unsupported", "section": None, "message": "Select the footer to edit it"})
    with pytest.raises(HTTPException, match="Select the footer"):
        ai.edit_section(hero, "Change the footer")


def test_prompt_rejects_different_section_id(monkeypatch, spec):
    hero = spec.sections[1]
    updated = hero.model_dump() | {"id": "different"}
    mock_openai(monkeypatch, {"status": "updated", "section": updated, "message": "Updated"})
    with pytest.raises(HTTPException, match="preserve"):
        ai.edit_section(hero, "Update this")


def mock_gemini(monkeypatch, result, *, status=200, finish="STOP"):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(status, json={"candidates": [{
            "finishReason": finish, "content": {"parts": [{"text": json.dumps(result)}]},
        }]})

    def post(url, **kwargs):
        with httpx.Client(transport=httpx.MockTransport(handler)) as http:
            return http.post(url, **kwargs)

    monkeypatch.delenv("FRONTDRAFT_AI_PROVIDER", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "fixture-key")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.setattr(ai.gemini, "post", post)
    return requests


def test_default_gemini_screenshot_request_and_validation(monkeypatch, client, spec):
    import base64

    page = spec.model_dump()
    page["sections"][1]["image"] = None
    requests = mock_gemini(monkeypatch, {"status": "mapped", "page": page, "message": "Mapped"})
    saved = []
    monkeypatch.setattr(api, "create_project", lambda *args: saved.append(args) or {"name": args[1].title})
    image = (SAMPLE / "cabin.png").read_bytes()
    response = client.post("/api/import/screenshot", content=image, headers={"Content-Type": "image/png"})
    assert response.status_code == 201
    assert saved[0][1].title == spec.title
    request, = requests
    assert str(request.url) == "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent"
    assert request.headers["x-goog-api-key"] == "fixture-key"
    payload = json.loads(request.content)
    inline = payload["contents"][0]["parts"][1]["inlineData"]
    assert inline["mimeType"] == "image/png"
    assert base64.b64decode(inline["data"]) == image
    config = payload["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert "anyOf" in config["responseJsonSchema"]["$defs"]["WirePage"]["properties"]["sections"]["items"]
    assert '"maxItems"' not in json.dumps(config["responseJsonSchema"])


def test_gemini_section_edit_uses_configured_model(monkeypatch, spec):
    hero = spec.sections[1]
    edited = hero.model_dump() | {"mobile_order": "image-first"}
    requests = mock_gemini(monkeypatch, {"status": "updated", "section": edited, "message": "Updated"})
    monkeypatch.setenv("GEMINI_MODEL", "gemini-custom")
    assert ai.edit_section(hero, "Put the photo first on mobile").model_dump() == edited
    request, = requests
    assert request.url.path.endswith("/gemini-custom:generateContent")
    parts = json.loads(request.content)["contents"][0]["parts"]
    assert len(parts) == 1
    assert "Put the photo first on mobile" in parts[0]["text"]


@pytest.mark.parametrize(("status", "finish", "result", "expected"), [
    (429, "STOP", {}, 429),
    (200, "MAX_TOKENS", {}, 422),
    (200, "STOP", {"status": "mapped", "page": {"title": "Invalid page"}}, 422),
])
def test_gemini_failure_does_not_create_project(monkeypatch, client, status, finish, result, expected):
    mock_gemini(monkeypatch, result, status=status, finish=finish)

    def unexpected(*args):
        pytest.fail("Gemini failure reached project storage")

    monkeypatch.setattr(api, "create_project", unexpected)
    response = client.post(
        "/api/import/screenshot", content=(SAMPLE / "cabin.png").read_bytes(),
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == expected

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.frontdraft import app as api
from backend.frontdraft import figma, figma_mapping
from backend.frontdraft.projects import SAMPLE
from backend.frontdraft.spec import PageSpec

URL = "https://www.figma.com/design/FrameKey/Client?node-id=1-2&mode=design"
RENDER = "https://figma-alpha-api.s3.us-west-2.amazonaws.com/render.png"


def text(name, value, href=None):
    node = {"type": "TEXT", "name": name, "characters": value}
    if href:
        node["style"] = {"hyperlink": {"url": href}}
    return node


def solid(red, green, blue):
    return [{"type": "SOLID", "color": {"r": red, "g": green, "b": blue, "a": 1}}]


@pytest.fixture
def frame():
    return {
        "id": "1:2", "name": "Client frame", "type": "FRAME", "fills": solid(1, 1, 1),
        "children": [
            {"id": "1:3", "name": "Hero", "type": "FRAME", "layoutMode": "HORIZONTAL",
             "paddingTop": 95, "paddingBottom": 105, "children": [
                 {"name": "Photo", "type": "RECTANGLE"}, text("Heading", "Use the exact design copy"),
                 text("Body", "Direct content from the design"),
                 {"name": "Button", "type": "FRAME", "fills": solid(0, .25, .5),
                  "children": [text("Label", "Book a stay", "https://example.com/book")]},
             ]},
        ],
    }


def mock_figma(monkeypatch, frame, render=RENDER, status=200):
    calls = []

    def handler(request):
        calls.append(request)
        path = request.url.path
        if path.endswith("/nodes"):
            return httpx.Response(status, headers={"Retry-After": "35"}, json={
                "name": "Client file", "nodes": {"1:2": {"document": frame} if frame else None},
            })
        if path.startswith("/v1/images/"):
            return httpx.Response(200, json={"images": {"1:2": render}})
        assert request.url.host == "figma-alpha-api.s3.us-west-2.amazonaws.com"
        return httpx.Response(200, content=(SAMPLE / "cabin.png").read_bytes(), headers={"Content-Type": "image/png"})

    monkeypatch.setenv("FIGMA_TOKEN", "test-token")
    monkeypatch.setattr(figma, "client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    return calls


def test_frame_import_maps_obvious_values_without_openai(monkeypatch, frame):
    calls = mock_figma(monkeypatch, frame)
    saved = []
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setitem(api.app.dependency_overrides, api.database, lambda: object())
    monkeypatch.setattr(api, "create_project", lambda *args: saved.append(args) or {"name": args[1].title})
    response = TestClient(api.app).post("/api/import/figma", json={"url": URL})
    assert response.status_code == 201
    _, spec, source, [(asset_id, image)], reference = saved[0]
    hero = spec.sections[0]
    assert source == "figma" and asset_id == reference and image.media_type == "image/png"
    assert hero.heading == "Use the exact design copy"
    assert hero.action.href == "https://example.com/book"
    assert hero.variant == "split" and hero.mobile_order == "image-first"
    assert spec.theme.background == "#ffffff" and spec.theme.accent == "#004080"
    assert spec.theme.spacing == "spacious"
    assert [request.url.path for request in calls] == ["/v1/files/FrameKey/nodes", "/v1/images/FrameKey", "/render.png"]
    assert [request.headers.get("X-Figma-Token") for request in calls] == ["test-token", "test-token", None]
    assert calls[0].url.params["ids"] == calls[1].url.params["ids"] == "1:2"


def test_ambiguous_frame_uses_render_and_nodes(monkeypatch, frame):
    frame["children"][0]["name"] = "Client header"
    mock_figma(monkeypatch, frame)
    captured = []

    def interpret(image, context):
        captured.append((image, context))
        data = PageSpec.model_validate_json((SAMPLE / "page.json").read_text()).model_dump()
        data["sections"][1]["image"] = None
        return PageSpec.model_validate(data)

    monkeypatch.setattr(figma_mapping.ai, "import_page", interpret)
    spec = figma_mapping.map_frame(figma.get_frame(URL))
    assert captured[0][0].media_type == "image/png"
    assert "Use the exact design copy" in captured[0][1]
    assert spec.theme.background == "#ffffff"


@pytest.mark.parametrize("url", [
    "https://www.figma.com/design/FrameKey/no-node",
    "https://www.figma.com.evil.example/design/FrameKey/no?node-id=1-2",
    "https://www.figma.com/design/FrameKey/no?node-id=1-2&node-id=2-3",
    "https://figma.com@evil.example/design/FrameKey/Client?node-id=1-2",
])
def test_rejects_invalid_figma_links(url):
    with pytest.raises(HTTPException) as error:
        figma.parse_frame_url(url)
    assert error.value.status_code == 422


@pytest.mark.parametrize(("status", "expected", "message"), [
    (403, 403, "file_content:read"),
    (429, 429, "35 seconds"),
    (200, 404, "could not find that node"),
])
def test_actionable_figma_errors(monkeypatch, status, expected, message):
    mock_figma(monkeypatch, None, status=status)
    with pytest.raises(HTTPException, match=message) as error:
        figma.get_frame(URL)
    assert error.value.status_code == expected


def test_rejects_untrusted_render_url_before_download(monkeypatch, frame):
    calls = mock_figma(monkeypatch, frame, render="https://images.example/render.png")
    with pytest.raises(HTTPException, match="unrecognized image host"):
        figma.get_frame(URL)
    assert len(calls) == 2

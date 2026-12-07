import base64
import os
import re

from fastapi import HTTPException
from httpx import RequestError, post

from .images import CheckedImage
from .spec import StrictModel

DEFAULT_MODEL = "gemini-3.8-flash"
API = "https://generativelanguage.googleapis.com/v1beta/models"


def gemini_schema(value):
    """Keep the response grammar small. Pydantic still enforces the full spec."""
    if isinstance(value, list):
        return [gemini_schema(item) for item in value]
    if not isinstance(value, dict):
        return value
    schema = {
        key: gemini_schema(item) for key, item in value.items()
        if key not in {"minLength", "maxLength", "pattern", "minItems", "maxItems"}
    }
    if schema.get("type") == "object" and "properties" in schema:
        schema["required"] = list(schema["properties"])
    return schema


def structured(response_type: type[StrictModel], instructions: str, text: str, image: CheckedImage | None):
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise HTTPException(503, "Set GEMINI_API_KEY on the server to use this feature")
    model = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_MODEL
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}", model):
        raise HTTPException(503, "Set GEMINI_MODEL to a Gemini model ID")

    parts = [{"text": text}]
    if image is not None:
        parts.append({"inlineData": {
            "mimeType": image.media_type, "data": base64.b64encode(image.data).decode("ascii"),
        }})
    try:
        response = post(
            f"{API}/{model}:generateContent", headers={"x-goog-api-key": key}, timeout=45,
            json={
                "systemInstruction": {"parts": [{"text": instructions}]},
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "responseJsonSchema": gemini_schema(response_type.model_json_schema()),
                    "maxOutputTokens": 8500,
                },
            },
        )
    except RequestError as error:
        raise HTTPException(502, "Gemini timed out or is unreachable. Retry the operation.") from error
    if response.status_code == 429:
        raise HTTPException(429, "Gemini is rate limiting this key or its quota is exhausted. Check usage and retry.")
    if response.status_code >= 500:
        raise HTTPException(502, "Gemini could not complete the request. Retry the operation.")
    if not response.is_success:
        raise HTTPException(502, "Gemini rejected the request. Check the server key, model, and model access.")

    try:
        candidates = response.json().get("candidates", [])
        candidate = next(iter(candidates), {})
        if candidate.get("finishReason") != "STOP":
            raise HTTPException(422, "Gemini did not return a complete supported result. Try a simpler reference or request.")
        text = "".join(part.get("text", "") for part in candidate["content"]["parts"] if not part.get("thought"))
        return response_type.model_validate_json(text)
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        raise HTTPException(422, "Gemini returned invalid page data. Try a simpler reference or request.") from error

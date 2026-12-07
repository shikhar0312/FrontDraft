import json
import os
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi import HTTPException

from .images import MAX_BYTES, CheckedImage, check_image

API = "https://api.figma.com/v1"
MAX_NODE_BYTES = 4 * 1024 * 1024
RENDER_HOSTS = {
    "figma-alpha-api.s3.amazonaws.com",
    "figma-alpha-api.s3.us-west-2.amazonaws.com",
    "s3-alpha.figma.com",
    "s3-alpha-sig.figma.com",
}


@dataclass(frozen=True)
class Frame:
    file_name: str
    node: dict
    image: CheckedImage


def parse_frame_url(value: str) -> tuple[str, str]:
    value = value.strip()
    try:
        if any(ord(char) <= 32 for char in value) or "\\" in value:
            raise ValueError
        url = urlsplit(value)
        if (
            url.scheme != "https" or url.hostname not in {"www.figma.com", "figma.com"}
            or url.username is not None or url.password is not None or url.port not in {None, 443}
        ):
            raise ValueError
        file_match = re.fullmatch(r"/(?:design|file)/([a-zA-Z0-9]{1,128})(?:/[^/]*)?/?", url.path)
        if not file_match:
            raise ValueError
        query = parse_qs(url.query, max_num_fields=40)
    except ValueError as error:
        raise HTTPException(422, "Paste a Figma Design URL copied from a frame selection") from error
    ids = query.get("node-id", [])
    if len(ids) != 1 or not re.fullmatch(r"[0-9]{1,16}[:-][0-9]{1,16}", ids[0]):
        raise HTTPException(422, "The Figma URL needs a valid node-id. Select a frame and use Copy link to selection.")
    return file_match[1], ids[0].replace("-", ":")


def client() -> httpx.Client:
    return httpx.Client(timeout=20, follow_redirects=False, trust_env=False)


def get_bytes(http: httpx.Client, url: str, limit: int, **kwargs) -> tuple[bytes, str]:
    with http.stream("GET", url, **kwargs) as response:
        status = response.status_code
        if status == 429:
            retry = response.headers.get("Retry-After", "")
            wait = f" in about {retry} seconds" if re.fullmatch(r"[0-9]{1,9}", retry) else " later"
            raise HTTPException(429, f"Figma rate limit reached. Retry{wait} or use screenshot import.")
        if status in {401, 403}:
            raise HTTPException(403, "Figma denied access. Check the token's file_content:read scope and access to the file.")
        if status == 404:
            raise HTTPException(404, "Figma could not find this file or frame. Check the link and file access.")
        if status != 200:
            raise HTTPException(502, "Figma could not supply the frame. Try again or use screenshot import.")
        data = bytearray()
        for chunk in response.iter_bytes(chunk_size=64 * 1024):
            if len(data) + len(chunk) > limit:
                raise HTTPException(422, "This Figma frame is too large. Select a smaller frame or use screenshot import.")
            data.extend(chunk)
        return bytes(data), response.headers.get("content-type", "").split(";", 1)[0].lower()


def get_json(http: httpx.Client, url: str, token: str, **params) -> dict:
    body, _ = get_bytes(http, url, MAX_NODE_BYTES, headers={"X-Figma-Token": token}, params=params)
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError) as error:
        raise HTTPException(502, "Figma returned unreadable frame data. Try again.") from error
    if not isinstance(payload, dict):
        raise HTTPException(502, "Figma returned an unexpected frame response")
    return payload


def validate_render_url(value: str):
    try:
        url = urlsplit(value)
        if (
            url.scheme == "https" and url.hostname in RENDER_HOSTS and url.port in {None, 443}
            and url.username is None and url.password is None and not url.fragment
            and url.path not in {"", "/"} and not any(ord(char) <= 32 for char in value) and "\\" not in value
        ):
            return
    except ValueError:
        pass
    raise HTTPException(502, "Figma returned an unrecognized image host. Export the frame as PNG and use screenshot import.")


def get_frame(url: str) -> Frame:
    key, node_id = parse_frame_url(url)
    token = os.getenv("FIGMA_TOKEN", "").strip()
    if not token:
        raise HTTPException(503, "Set FIGMA_TOKEN on the server or use screenshot import")
    try:
        with client() as http:
            response = get_json(http, f"{API}/files/{key}/nodes", token, ids=node_id, depth=8)
            nodes = response.get("nodes")
            record = nodes.get(node_id) if isinstance(nodes, dict) else None
            node = record.get("document") if isinstance(record, dict) else None
            if not isinstance(node, dict):
                raise HTTPException(404, "Figma could not find that node. Copy the link directly from the selected frame.")
            if node.get("type") != "FRAME":
                raise HTTPException(422, "This link selects a layer. Select the landing page frame and copy its link.")
            images = get_json(http, f"{API}/images/{key}", token, ids=node_id, format="png", scale=1).get("images")
            render_url = images.get(node_id) if isinstance(images, dict) else None
            if not isinstance(render_url, str):
                raise HTTPException(422, "Figma could not render this frame. Check that it is visible, or import a screenshot.")
            validate_render_url(render_url)
            data, media_type = get_bytes(http, render_url, MAX_BYTES)
    except httpx.HTTPError as error:
        raise HTTPException(502, "Figma could not be reached. Check your connection and retry.") from error
    try:
        image = check_image(data)
        if media_type not in {image.media_type, "application/octet-stream"}:
            raise ValueError("Unexpected image content type")
    except ValueError as error:
        raise HTTPException(502, "The Figma render was not a supported image. Export a screenshot and import it.") from error
    return Frame(str(response.get("name") or "Figma frame"), node, image)

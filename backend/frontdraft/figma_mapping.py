import json
import math
import re

from fastapi import HTTPException
from pydantic import ValidationError

from . import ai
from .figma import Frame
from .spec import Link, PageSpec, SECTION_TYPES, Section

CONTAINERS = {"FRAME", "GROUP", "INSTANCE", "COMPONENT"}
TYPES = {"navbar": "navbar", "navigation": "navbar", "hero": "hero", "features": "features",
         "feature grid": "features", "cta": "cta", "call to action": "cta", "footer": "footer"}


def children(node: dict) -> list[dict]:
    return [item for item in node.get("children", []) if isinstance(item, dict) and item.get("visible", True)]


def name(node: dict) -> str:
    return re.sub(r"[-_\s]+", " ", str(node.get("name", "")).strip().lower())


def walk(node: dict):
    yield node
    for item in children(node):
        yield from walk(item)


def named(node: dict, label: str) -> dict:
    matches = [item for item in walk(node) if name(item) == label]
    return matches[0] if len(matches) == 1 else {}


def copy(node: dict) -> str:
    if node.get("type") == "TEXT":
        return str(node.get("characters") or "").strip()
    return ""


def fill(node: dict) -> str | None:
    fills = [paint for paint in node.get("fills", []) if paint.get("visible", True)]
    if len(fills) != 1:
        return None
    paint = fills[0]
    color = paint.get("color", {})
    rgb = [color.get(channel) for channel in "rgb"]
    if (
        paint.get("type") != "SOLID" or paint.get("opacity", 1) != 1 or color.get("a", 1) != 1
        or any(not isinstance(value, (float, int)) or not 0 <= value <= 1 for value in rgb)
    ):
        return None
    return "#" + "".join(f"{round(value * 255):02x}" for value in rgb)


def text_link(node: dict, anchors: dict) -> Link | None:
    text = [item for item in walk(node) if copy(item)]
    if len(text) != 1:
        return None
    item = text[0]
    hyperlink = item.get("style", {}).get("hyperlink") or {}
    target = hyperlink.get("url") or anchors.get(hyperlink.get("nodeID"))
    if not target:
        return None
    try:
        return Link(label=copy(item), href=target)
    except ValidationError:
        return None


def link_list(node: dict, anchors: dict) -> list[Link] | None:
    links = [text_link(item, anchors) for item in children(named(node, "links"))]
    return links if all(link is not None for link in links) else None


def section_from_node(node: dict, section_id: str, anchors: dict) -> Section | None:
    component = TYPES.get(name(node))
    if not component or node.get("type") not in CONTAINERS:
        return None
    heading = copy(named(node, "heading"))
    body = copy(named(node, "body"))
    button = named(node, "button")
    action = text_link(button, anchors)
    layout = node.get("layoutMode")
    if component != "features" and layout not in {"HORIZONTAL", "VERTICAL"}:
        return None
    horizontal = layout == "HORIZONTAL"
    if component in {"navbar", "hero", "cta"} and button and action is None:
        return None

    if component == "navbar":
        data = {"brand": copy(named(node, "brand")), "links": link_list(node, anchors),
                "action": action, "variant": "inline" if horizontal else "centered"}
    elif component == "hero":
        first = next(iter(children(node)), {})
        data = {"heading": heading, "body": body, "action": action, "eyebrow": copy(named(node, "eyebrow")) or None,
                "variant": "split" if horizontal else "centered",
                "mobile_order": "image-first" if name(first) in {"image", "photo"} else "content-first"}
    elif component == "features":
        cards = children(named(node, "items"))
        data = {"heading": heading, "variant": "cards" if named(node, "items").get("layoutMode") == "HORIZONTAL" else "list",
                "items": [{"title": copy(named(card, "title")), "body": copy(named(card, "body"))} for card in cards]}
    elif component == "cta":
        data = {"heading": heading, "body": body, "action": action, "variant": "inline" if horizontal else "centered"}
    else:
        data = {"brand": copy(named(node, "brand")), "note": copy(named(node, "note")),
                "links": link_list(node, anchors), "variant": "inline" if horizontal else "stacked"}
    try:
        return SECTION_TYPES[component].model_validate({"id": section_id, "type": component, **data})
    except ValidationError:
        return None


def theme_from_frame(node: dict, sections: list[dict]) -> dict:
    hero = next((item for item in sections if TYPES.get(name(item)) == "hero"), {})
    features = next((item for item in sections if TYPES.get(name(item)) == "features"), {})
    button = named(hero, "button")
    text = next((item for item in walk(button) if copy(item)), {})
    colors = {"background": fill(node), "foreground": fill(named(hero, "heading")), "accent": fill(button),
              "accent_text": fill(text), "surface": fill(features)}
    result = {key: value for key, value in colors.items() if value}
    spacing = [hero.get(key) for key in ("paddingTop", "paddingBottom")]
    if all(isinstance(value, (int, float)) and math.isfinite(value) and value >= 0 for value in spacing):
        average = sum(spacing) / len(spacing)
        result["spacing"] = "compact" if average < 48 else "spacious" if average > 88 else "comfortable"
    return result


def node_context(node: dict) -> str:
    rows = []
    for item in walk(node):
        entry = {key: item[key] for key in (
            "name", "type", "layoutMode", "itemSpacing", "paddingTop", "paddingBottom",
            "paddingLeft", "paddingRight", "primaryAxisAlignItems", "counterAxisAlignItems",
            "absoluteBoundingBox",
        ) if key in item}
        if copy(item):
            entry["text"] = copy(item)[:500]
            entry["hyperlink"] = item.get("style", {}).get("hyperlink")
        if color := fill(item):
            entry["solidFill"] = color
        rows.append(entry)
        if len(rows) >= 140:
            break
    return "Figma layers in document order (bounded):\n" + json.dumps(rows, ensure_ascii=False)[:24000]


def map_frame(frame: Frame) -> PageSpec:
    nodes = children(frame.node)
    anchors = {node.get("id"): f"#section-{index}" for index, node in enumerate(nodes, 1) if node.get("id")}
    mapped = [section_from_node(node, f"section-{index}", anchors) for index, node in enumerate(nodes, 1)]
    tokens = theme_from_frame(frame.node, nodes)
    if 0 < len(mapped) <= 20 and all(section is not None for section in mapped):
        title = str(frame.node.get("name") or frame.file_name).strip()[:100] or "Figma landing page"
        return PageSpec.model_validate({"title": title, "theme": tokens, "sections": mapped})

    try:
        spec = ai.import_page(frame.image, node_context(frame.node))
    except HTTPException as error:
        if error.status_code == 503:
            raise HTTPException(503, "This Figma layout needs vision mapping. Set OPENAI_API_KEY or use screenshot import with a model configured.") from error
        if error.status_code == 422:
            raise HTTPException(422, f"{error.detail} Select a simpler frame or try importing a screenshot.") from error
        raise

    # Preserve unambiguous direct mappings when the model produced the same section sequence.
    data = spec.model_dump()
    data["theme"].update(tokens)
    if len(mapped) == len(spec.sections) and all(
        section is None or section.type == target.type for section, target in zip(mapped, spec.sections)
    ):
        replacement_ids = {f"#section-{index}": f"#{target.id}" for index, target in enumerate(spec.sections, 1)}
        for index, section in enumerate(mapped):
            if section is None:
                continue
            entry = section.model_dump() | {"id": spec.sections[index].id}
            links = entry.get("links", []) + ([entry["action"]] if entry.get("action") else [])
            for link in links:
                link["href"] = replacement_ids.get(link["href"], link["href"])
            data["sections"][index] = entry
    return PageSpec.model_validate(data)

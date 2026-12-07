from io import BytesIO
from zipfile import ZipFile

import pytest
from pydantic import ValidationError

from backend.frontdraft.projects import SAMPLE, SAMPLE_IMAGE
from backend.frontdraft.renderer import export_zip, render
from backend.frontdraft.spec import Hero, Link, PageSpec, replace_section


@pytest.fixture
def spec():
    return PageSpec.model_validate_json((SAMPLE / "page.json").read_text())


@pytest.mark.parametrize("href", ["javascript:alert(1)", "//example.org", "https://example.org\\x"])
def test_rejects_unsafe_links(href):
    with pytest.raises(ValidationError):
        Link(label="Click", href=href)


def test_invalid_asset_and_duplicate_section(spec):
    data = spec.model_dump()
    data["sections"][1]["image"] = "../private.png"
    data["sections"][1]["id"] = data["sections"][0]["id"]
    with pytest.raises(ValidationError, match="pattern"):
        PageSpec.model_validate(data)
    data["sections"][1]["image"] = None
    with pytest.raises(ValidationError, match="unique"):
        PageSpec.model_validate(data)


def test_section_local_update(spec):
    hero = spec.sections[1]
    assert isinstance(hero, Hero)
    replacement = Hero.model_validate(hero.model_dump() | {"mobile_order": "image-first"})
    changed = replace_section(spec, hero.id, replacement)
    assert changed.sections[1] == replacement
    assert changed.sections[:1] + changed.sections[2:] == spec.sections[:1] + spec.sections[2:]
    assert changed.theme == spec.theme
    with pytest.raises(ValueError, match="preserve"):
        replace_section(spec, hero.id, spec.sections[0])


def test_export_uses_shared_renderer_and_relative_assets(spec):
    assets = {SAMPLE_IMAGE: SAMPLE / "cabin.png"}
    with ZipFile(BytesIO(export_zip(spec, assets))) as zip_file:
        path = f"assets/{SAMPLE_IMAGE}.png"
        assert set(zip_file.namelist()) == {"index.html", "styles.css", path}
        assert zip_file.read(path) == assets[SAMPLE_IMAGE].read_bytes()
        assert zip_file.read("index.html").decode() == render(spec, {SAMPLE_IMAGE: path})
        assert b"@media" in zip_file.read("styles.css")


def test_html_escapes_copy(spec):
    data = spec.model_dump()
    data["sections"][1]["heading"] = "<script>alert(1)</script>"
    html = render(PageSpec.model_validate(data), {SAMPLE_IMAGE: "./asset.png"})
    assert "<script>" not in html
    assert "&lt;script&gt;" in html

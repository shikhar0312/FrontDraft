"""Run against the local Vite, FastAPI, and PostgreSQL stack."""

import os
from pathlib import Path
from zipfile import ZipFile

import pytest
from playwright.sync_api import expect, sync_playwright

BASE_URL = os.environ.get("FRONTDRAFT_BROWSER_URL")
pytestmark = pytest.mark.skipif(not BASE_URL, reason="Set FRONTDRAFT_BROWSER_URL to run browser checks")


def test_edit_undo_reload_and_open_export(tmp_path):
    with sync_playwright() as playwright:
        executable = os.environ.get("FRONTDRAFT_CHROMIUM")
        browser = playwright.chromium.launch(executable_path=executable)
        page = browser.new_page(viewport={"width": 1600, "height": 1000}, accept_downloads=True)
        page.goto(BASE_URL)
        page.get_by_role("button", name="Open the sample").click()
        reference = page.get_by_role("img", name="Fern & Field design reference")
        expect(reference).to_be_visible()
        assert reference.evaluate("(img) => img.decode().then(() => img.naturalWidth)") > 0
        iframe = page.locator('iframe[title="Landing page preview"]')
        expect(iframe).to_have_attribute("sandbox", "")
        preview = iframe.content_frame
        hero = preview.get_by_role("heading", name="A little closer to the wild.")
        expect(hero).to_be_visible()
        photo = preview.get_by_role("img", name="A cabin in a layered forest landscape")
        assert photo.evaluate("(img) => img.decode().then(() => img.naturalWidth)") > 0
        page.get_by_label("Heading", exact=True).fill("A weekend in the woods.")
        page.get_by_label("Mobile order").select_option("image-first")
        changed = preview.get_by_role("heading", name="A weekend in the woods.")
        expect(changed).to_be_visible()
        page.get_by_role("button", name="Save edits").click()
        expect(page.get_by_text("Revision 2")).to_be_visible()
        page.get_by_role("button", name="Mobile", exact=True).click()
        expect(page.get_by_role("button", name="Mobile", exact=True)).to_have_attribute("aria-pressed", "true")
        assert iframe.evaluate("(frame) => frame.clientWidth") <= 390
        assert photo.evaluate("(img) => getComputedStyle(img).order") == "-1"
        page.get_by_role("button", name="Desktop", exact=True).click()
        assert iframe.evaluate("(frame) => frame.clientWidth") > 600
        page.get_by_role("button", name="Undo", exact=True).click()
        expect(hero).to_be_visible()
        page.reload()
        expect(hero).to_be_visible()
        expect(page.get_by_text("Revision 1")).to_be_visible()
        with page.expect_download() as download:
            page.get_by_role("link", name="Export ZIP").click()
        with ZipFile(download.value.path()) as archive:
            archive.extractall(tmp_path)
        page.goto((Path(tmp_path) / "index.html").as_uri())
        expect(page.get_by_role("heading", name="A little closer to the wild.")).to_be_visible()
        assert page.locator(".hero-media").evaluate("(img) => img.decode().then(() => img.naturalWidth)") > 0
        assert page.locator(".hero").evaluate("(hero) => getComputedStyle(hero).display") == "grid"
        browser.close()

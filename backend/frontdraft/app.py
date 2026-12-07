from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import Field
from fastapi.responses import FileResponse, HTMLResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ai
from .db import STORAGE, Asset, Project, Revision, session_factory
from .figma import get_frame
from .figma_mapping import map_frame
from .images import CheckedImage, check_image, read_upload
from .projects import (
    PREVIEW_POLICY, SAMPLE, SAMPLE_IMAGE, active_revision, check_revision, create_project,
    get_assets, get_project, save_revision, snapshot, store_image,
)
from .renderer import render, styles, export_zip
from .spec import Hero, PageSpec, StrictModel, replace_section


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.sessions = session_factory()
    try:
        yield
    finally:
        app.state.sessions.kw["bind"].dispose()


app = FastAPI(title="FrontDraft", lifespan=lifespan)


def database(request: Request):
    with request.app.state.sessions() as db:
        yield db


class ExpectedRevision(StrictModel):
    revision: int


class Edit(ExpectedRevision):
    spec: PageSpec


@app.get("/api/projects")
def projects(db: Session = Depends(database)):
    return [
        {"id": project.id, "name": project.name, "source": project.source}
        for project in db.scalars(select(Project).order_by(Project.created_at.desc()))
    ]


@app.post("/api/projects/sample", status_code=201)
def sample(db: Session = Depends(database)):
    spec = PageSpec.model_validate_json((SAMPLE / "page.json").read_text())
    asset_id, reference_id = uuid4().hex, uuid4().hex
    draft = spec.model_dump()
    for section in draft["sections"]:
        if section.get("image") == SAMPLE_IMAGE:
            section["image"] = asset_id
    images = [
        (asset_id, check_image((SAMPLE / "cabin.png").read_bytes())),
        (reference_id, check_image((SAMPLE / "reference.png").read_bytes())),
    ]
    return create_project(db, PageSpec.model_validate(draft), "sample", images, reference_id)


@app.get("/api/projects/{project_id}")
def project(project_id: UUID, db: Session = Depends(database)):
    return snapshot(db, get_project(db, project_id))


@app.put("/api/projects/{project_id}")
def edit(project_id: UUID, change: Edit, db: Session = Depends(database)):
    with db.begin():
        project = get_project(db, project_id, lock=True)
        check_revision(project, change.revision)
        return save_revision(db, project, change.spec)


@app.post("/api/projects/{project_id}/undo")
def undo(project_id: UUID, change: ExpectedRevision, db: Session = Depends(database)):
    with db.begin():
        project = get_project(db, project_id, lock=True)
        check_revision(project, change.revision)
        previous = active_revision(db, project).parent
        if previous is None:
            raise HTTPException(409, "There are no edits to undo")
        project.active_revision = previous
        return snapshot(db, project)


@app.get("/api/projects/{project_id}/assets/{asset_id}")
def asset(project_id: UUID, asset_id: str, db: Session = Depends(database)):
    record = db.get(Asset, asset_id)
    if record is None or record.project_id != project_id or not (STORAGE / record.path).is_file():
        raise HTTPException(404, "Asset not found")
    return FileResponse(STORAGE / record.path, media_type=record.media_type, headers={"X-Content-Type-Options": "nosniff"})


@app.get("/api/projects/{project_id}/preview")
def preview(project_id: UUID, db: Session = Depends(database)):
    project = get_project(db, project_id)
    revision = active_revision(db, project)
    spec = PageSpec.model_validate(revision.spec)
    paths = {key: f"./assets/{key}" for key in get_assets(db, project, spec)}
    return HTMLResponse(render(spec, paths, f"./styles/{revision.number}.css"), headers={
        "Content-Security-Policy": PREVIEW_POLICY, "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
    })


@app.post("/api/projects/{project_id}/preview")
def draft_preview(project_id: UUID, change: Edit, db: Session = Depends(database)):
    project = get_project(db, project_id)
    check_revision(project, change.revision)
    paths = {key: f"/api/projects/{project.id}/assets/{key}" for key in get_assets(db, project, change.spec)}
    return {"html": render(change.spec, paths, draft=True)}


@app.get("/api/projects/{project_id}/styles/{number}.css")
def preview_styles(project_id: UUID, number: int, db: Session = Depends(database)):
    revision = db.get(Revision, (project_id, number))
    if revision is None:
        raise HTTPException(404, "Revision not found")
    return Response(styles(PageSpec.model_validate(revision.spec)), media_type="text/css")


@app.get("/api/projects/{project_id}/export")
def export(project_id: UUID, db: Session = Depends(database)):
    project = get_project(db, project_id)
    spec = PageSpec.model_validate(active_revision(db, project).spec)
    return Response(
        export_zip(spec, get_assets(db, project, spec)), media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="frontdraft-site.zip"'},
    )


class PromptEdit(ExpectedRevision):
    prompt: str = Field(min_length=1, max_length=600)


@app.post("/api/import/screenshot", status_code=201)
def import_screenshot(image: CheckedImage = Depends(read_upload), db: Session = Depends(database)):
    spec = ai.import_page(image)
    reference = uuid4().hex
    return create_project(db, spec, "screenshot", [(reference, image)], reference)


@app.post("/api/projects/{project_id}/sections/{section_id}/prompt")
def prompt_section(project_id: UUID, section_id: str, change: PromptEdit, db: Session = Depends(database)):
    project = get_project(db, project_id)
    check_revision(project, change.revision)
    spec = PageSpec.model_validate(active_revision(db, project).spec)
    section = next((section for section in spec.sections if section.id == section_id), None)
    if section is None:
        raise HTTPException(404, "Section not found")
    db.rollback()

    if not change.prompt.strip():
        raise HTTPException(422, "Describe the change you want to make")
    replacement = ai.edit_section(section, change.prompt.strip())
    updated = replace_section(spec, section_id, replacement)
    with db.begin():
        project = get_project(db, project_id, lock=True)
        check_revision(project, change.revision)
        return save_revision(db, project, updated)


@app.post("/api/projects/{project_id}/sections/{section_id}/image")
def replace_image(
    project_id: UUID, section_id: str, revision: int,
    image: CheckedImage = Depends(read_upload), db: Session = Depends(database),
):
    created_files: list[Path] = []
    try:
        with db.begin():
            project = get_project(db, project_id, lock=True)
            check_revision(project, revision)
            spec = PageSpec.model_validate(active_revision(db, project).spec)
            hero = next((section for section in spec.sections if section.id == section_id), None)
            if not isinstance(hero, Hero):
                raise HTTPException(422, "Only a hero section accepts an image asset")
            asset_id = uuid4().hex
            updated = replace_section(spec, section_id, Hero.model_validate(hero.model_dump() | {"image": asset_id}))
            store_image(db, project, asset_id, image, created_files)
            db.flush()
            return save_revision(db, project, updated)
    except Exception:
        for path in created_files:
            path.unlink(missing_ok=True)
        raise


class FigmaImport(StrictModel):
    url: str = Field(min_length=1, max_length=2048)


@app.post("/api/import/figma", status_code=201)
def import_figma(change: FigmaImport, db: Session = Depends(database)):
    frame = get_frame(change.url)
    spec = map_frame(frame)
    reference = uuid4().hex
    return create_project(db, spec, "figma", [(reference, frame.image)], reference)

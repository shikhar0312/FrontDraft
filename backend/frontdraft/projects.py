from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import STORAGE, Asset, Project, Revision
from .images import CheckedImage
from .spec import PageSpec

SAMPLE = Path(__file__).parent / "sample"
SAMPLE_IMAGE = "00000000000000000000000000000001"
PREVIEW_POLICY = "sandbox; default-src 'none'; style-src 'self'; img-src 'self'; form-action 'none'; base-uri 'none'"


def get_project(db: Session, project_id: UUID, *, lock: bool = False) -> Project:
    statement = select(Project).where(Project.id == project_id)
    project = db.scalar(statement.with_for_update() if lock else statement)
    if project is None:
        raise HTTPException(404, "Project not found")
    return project


def active_revision(db: Session, project: Project) -> Revision:
    return db.get(Revision, (project.id, project.active_revision))


def snapshot(db: Session, project: Project) -> dict:
    revision = active_revision(db, project)
    return {
        "id": project.id, "name": project.name, "revision": revision.number,
        "can_undo": revision.parent is not None, "spec": revision.spec, "source": project.source,
        "reference_url": f"/api/projects/{project.id}/assets/{project.reference_asset}" if project.reference_asset else None,
    }


def get_assets(db: Session, project: Project, spec: PageSpec) -> dict[str, Path]:
    available = {
        asset.id: STORAGE / asset.path
        for asset in db.scalars(select(Asset).where(Asset.project_id == project.id, Asset.id.in_(spec.asset_ids)))
    }
    if spec.asset_ids - available.keys():
        raise HTTPException(422, "The page refers to an asset outside this project")
    if any(not path.is_file() for path in available.values()):
        raise HTTPException(409, "A referenced asset is missing from local storage")
    return available


def check_revision(project: Project, expected: int):
    if project.active_revision != expected:
        raise HTTPException(409, "The project changed. Reopen it before saving this edit.")


def save_revision(db: Session, project: Project, spec: PageSpec) -> dict:
    get_assets(db, project, spec)
    previous = active_revision(db, project)
    data = spec.model_dump(mode="json")
    if previous.spec != data:
        number = project.latest_revision + 1
        db.add(Revision(project_id=project.id, number=number, parent=previous.number, spec=data))
        db.flush()
        project.active_revision = project.latest_revision = number
    return snapshot(db, project)


def create_project(db: Session, spec: PageSpec, source: str, images: list[tuple[str, CheckedImage]], reference: str | None):
    project = Project(id=uuid4(), name=spec.title, source=source, active_revision=None, latest_revision=1, reference_asset=reference)
    created_files: list[Path] = []
    try:
        db.add(project)
        db.flush()
        for asset_id, image in images:
            store_image(db, project, asset_id, image, created_files)
        db.flush()
        get_assets(db, project, spec)
        db.add(Revision(project_id=project.id, number=1, parent=None, spec=spec.model_dump(mode="json")))
        db.flush()
        project.active_revision = 1
        result = snapshot(db, project)
        db.commit()
        return result
    except Exception:
        for path in created_files:
            path.unlink(missing_ok=True)
        raise


def store_image(db: Session, project: Project, asset_id: str, image: CheckedImage, created_files: list[Path]):
    relative = Path(str(project.id)) / f"{asset_id}{image.extension}"
    path = STORAGE / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    created_files.append(path)
    path.write_bytes(image.data)
    db.add(Asset(
        id=asset_id, project_id=project.id, path=relative.as_posix(),
        media_type=image.media_type, width=image.width, height=image.height, byte_size=len(image.data),
    ))

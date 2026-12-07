from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from .spec import PageSpec

TEMPLATES = Path(__file__).parent / "templates"
jinja = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(), undefined=StrictUndefined)


def render(spec: PageSpec, assets: dict[str, str], stylesheet: str = "styles.css", *, draft: bool = False) -> str:
    if spec.asset_ids - assets.keys():
        raise ValueError("The page refers to a missing asset")
    return jinja.get_template("page.html").render(
        spec=spec, assets=assets, stylesheet=stylesheet, inline_styles=styles(spec) if draft else None,
    )


def styles(spec: PageSpec) -> str:
    colors = spec.theme.model_dump(exclude={"spacing"})
    tokens = "".join(f"--{key.replace('_', '-')}:{value};" for key, value in colors.items())
    return f":root {{{tokens}}}\n" + (TEMPLATES / "site.css").read_text()


def export_zip(spec: PageSpec, assets: dict[str, Path]) -> bytes:
    paths = {key: f"assets/{key}{assets[key].suffix}" for key in spec.asset_ids}
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("index.html", render(spec, paths))
        archive.writestr("styles.css", styles(spec))
        for key, path in sorted(paths.items()):
            archive.write(assets[key], path)
    return output.getvalue()

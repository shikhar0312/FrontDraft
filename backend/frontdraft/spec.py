from typing import Annotated, Literal, Union
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


Short = Annotated[str, StringConstraints(min_length=1, max_length=100)]
Copy = Annotated[str, StringConstraints(min_length=1, max_length=500)]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,39}$")]
AssetId = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
Color = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]


class Link(StrictModel):
    label: Short
    href: Annotated[str, StringConstraints(min_length=1, max_length=512)]

    @field_validator("href")
    @classmethod
    def safe_href(cls, value: str) -> str:
        if any(ord(char) <= 32 or ord(char) == 127 for char in value) or "\\" in value:
            raise ValueError("Links cannot contain whitespace or backslashes")
        url = urlsplit(value)
        if value.startswith("#") and url.fragment:
            return value
        if url.scheme in {"https", "http"} and url.hostname and not url.username and not url.password:
            return value
        if url.scheme == "mailto" and "@" in url.path and not url.netloc:
            return value
        raise ValueError("Use an HTTP(S) link, mailto link, or page anchor")


class Theme(StrictModel):
    background: Color = "#f4f4ea"
    foreground: Color = "#183328"
    accent: Color = "#214b37"
    accent_text: Color = "#ffffff"
    surface: Color = "#e7ebdc"
    spacing: Literal["compact", "comfortable", "spacious"] = "comfortable"


class SectionBase(StrictModel):
    id: Identifier


class Navbar(SectionBase):
    type: Literal["navbar"]
    variant: Literal["inline", "centered"] = "inline"
    brand: Short
    links: list[Link] = Field(max_length=5)
    action: Link | None = None


class Hero(SectionBase):
    type: Literal["hero"]
    variant: Literal["split", "centered"] = "split"
    eyebrow: Short | None = None
    heading: Short
    body: Copy
    action: Link | None = None
    image: AssetId | None = None
    image_alt: str = Field(default="", max_length=160)
    mobile_order: Literal["content-first", "image-first"] = "content-first"


class Feature(StrictModel):
    title: Short
    body: Copy


class FeatureGrid(SectionBase):
    type: Literal["features"]
    variant: Literal["cards", "list"] = "cards"
    heading: Short
    items: list[Feature] = Field(min_length=1, max_length=6)


class CTA(SectionBase):
    type: Literal["cta"]
    variant: Literal["centered", "inline"] = "centered"
    heading: Short
    body: Copy
    action: Link


class Footer(SectionBase):
    type: Literal["footer"]
    variant: Literal["inline", "stacked"] = "inline"
    brand: Short
    note: Copy
    links: list[Link] = Field(max_length=5)


Section = Annotated[Union[Navbar, Hero, FeatureGrid, CTA, Footer], Field(discriminator="type")]
SECTION_TYPES = {model.model_fields["type"].annotation.__args__[0]: model for model in (Navbar, Hero, FeatureGrid, CTA, Footer)}


class PageSpec(StrictModel):
    version: Literal[1] = 1
    title: Short
    description: str = Field(default="", max_length=500)
    theme: Theme
    sections: list[Section] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def unique_sections(self):
        ids = [section.id for section in self.sections]
        if len(ids) != len(set(ids)):
            raise ValueError("Section IDs must be unique")
        return self

    @property
    def asset_ids(self) -> set[str]:
        return {section.image for section in self.sections if isinstance(section, Hero) and section.image}


def replace_section(spec: PageSpec, section_id: str, replacement: Section) -> PageSpec:
    original = next((section for section in spec.sections if section.id == section_id), None)
    if original is None or replacement.id != section_id or replacement.type != original.type:
        raise ValueError("A section update must preserve its ID and component type")
    data = spec.model_dump()
    data["sections"] = [
        replacement.model_dump() if section.id == section_id else section.model_dump()
        for section in spec.sections
    ]
    return PageSpec.model_validate(data)

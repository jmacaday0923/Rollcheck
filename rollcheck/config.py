import tomllib
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Source:
    repo: str
    commit: str
    theme: str
    plugin: str


@dataclass(frozen=True)
class Setup:
    command: list[str]
    option: str
    value: str


@dataclass(frozen=True)
class Update:
    plugin: str
    to: str
    database: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Page:
    path: str
    contains: list[str]


@dataclass(frozen=True)
class Cart:
    product: str
    name: str


@dataclass(frozen=True)
class Site:
    name: str
    wordpress: str
    source: Source
    plugins: dict[str, str]
    setup: Setup
    pages: list[Page]
    cart: Cart | None = None
    updates: list[Update] = field(default_factory=list)


def load_site(path: Path) -> Site:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return Site(
        name=data["name"],
        wordpress=data["wordpress"],
        source=Source(**data["source"]),
        plugins=data["plugins"],
        setup=Setup(**data["setup"]),
        pages=[Page(**page) for page in data["pages"]],
        cart=Cart(**data["cart"]) if "cart" in data else None,
        updates=[Update(**update) for update in data["updates"]],
    )

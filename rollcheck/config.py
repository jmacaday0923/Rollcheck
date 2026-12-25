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
    package: Path | None = None  # a folder on this computer, instead of wordpress.org


PLANTED = Path(__file__).parent.parent / "planted"


@dataclass(frozen=True)
class Planted:
    """A plugin that breaks the site on purpose when it's updated, and what should catch it."""

    plugin: str
    breaks: list[str]
    still_passes: list[str]
    cause: str
    changes_database: bool = False

    @property
    def healthy(self) -> Update:
        return self.version("1.0.0")

    @property
    def broken(self) -> Update:
        return self.version("1.1.0")

    def version(self, version: str) -> Update:
        return Update(self.plugin, version, package=PLANTED / self.plugin / version)


@dataclass(frozen=True)
class Page:
    path: str
    contains: list[str]
    name: str = ""


@dataclass(frozen=True)
class Step:
    """One thing a customer does: open a path, click a selector, or see some text."""

    open: str = ""
    click: str = ""
    see: str = ""
    inside: str = "body"
    name: str = ""  # what a person would call the thing to click, or the place to look

    def __post_init__(self):
        if sum(map(bool, (self.open, self.click, self.see))) != 1:
            raise ValueError("Each step needs exactly one of open, click or see.")


@dataclass(frozen=True)
class Task:
    name: str
    steps: list[Step]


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
    tasks: list[Task] = field(default_factory=list)
    planted: list[Planted] = field(default_factory=list)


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
        tasks=[Task(task["name"], [Step(**step) for step in task["steps"]]) for task in data["tasks"]],
        planted=[Planted(**planted) for planted in data.get("planted", [])],
    )

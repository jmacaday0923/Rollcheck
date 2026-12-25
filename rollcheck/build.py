"""Builds a throwaway copy of a site from its public code, with fixed versions."""

import json
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .backup import COPY_MARK
from .config import Site
from .shell import WP, Runner, retry, run


class BuildError(RuntimeError):
    pass


@dataclass(frozen=True)
class Database:
    user: str
    password: str
    host: str = "127.0.0.1"


# Nothing may update itself or call out while a site is being tested.
CONSTANTS = {
    "WP_DEBUG": "true",
    "WP_DEBUG_LOG": "true",
    "WP_DEBUG_DISPLAY": "false",
    "DISABLE_WP_CRON": "true",
    "AUTOMATIC_UPDATER_DISABLED": "true",
    "WP_HTTP_BLOCK_EXTERNAL": "true",
    COPY_MARK: "true",
}
ALLOWED_HOSTS = "api.wordpress.org,downloads.wordpress.org"


def build(site: Site, path: Path, url: str, database: Database, runner: Runner = run) -> None:
    path = path.resolve()
    if path.exists() and any(path.iterdir()):
        raise BuildError(f"{path} already has files in it. Choose an empty folder.")
    path.mkdir(parents=True, exist_ok=True)

    wp = WP(path, runner)
    install_wordpress(wp, site, url, database)
    for slug, version in site.plugins.items():
        print(f"  {slug} {version}", flush=True)
        retry(lambda: wp("plugin", "install", slug, f"--version={version}", "--force"))
    copy_custom_code(site, path, runner)
    activate(wp, site)
    verify(wp, site)


def install_wordpress(wp: WP, site: Site, url: str, database: Database) -> None:
    print(f"  WordPress {site.wordpress}", flush=True)
    retry(lambda: wp("core", "download", f"--version={site.wordpress}", "--force"))
    wp(
        "config",
        "create",
        f"--dbname={database_name(site)}",
        f"--dbuser={database.user}",
        f"--dbhost={database.host}",
        "--prompt=dbpass",
        "--skip-check",
        stdin=database.password + "\n",
    )
    for name, value in CONSTANTS.items():
        wp("config", "set", name, value, "--raw")
    wp("config", "set", "WP_ACCESSIBLE_HOSTS", ALLOWED_HOSTS)

    # Fails if the database is already there, so an existing one is never reused.
    wp("db", "create")
    # With no password given, WP-CLI makes a random one. It isn't printed or kept.
    wp(
        "core",
        "install",
        f"--url={url}",
        f"--title={site.name}",
        "--admin_user=rollcheck",
        "--admin_email=rollcheck@example.com",
        "--skip-email",
    )


def database_name(site: Site) -> str:
    return "rollcheck_" + re.sub(r"[^a-z0-9]+", "_", site.name.lower())


def copy_custom_code(site: Site, path: Path, runner: Runner) -> None:
    source = site.source
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        checkout = Path(folder) / "source"
        runner(["git", "init", "--quiet", str(checkout)])
        git = ["git", "-C", str(checkout)]
        retry(lambda: runner([*git, "fetch", "--quiet", "--depth=1", source.repo, source.commit]))
        runner([*git, "checkout", "--quiet", "FETCH_HEAD"])
        shutil.copytree(checkout / source.theme, path / "wp-content/themes" / Path(source.theme).name)
        shutil.copytree(checkout / source.plugin, path / "wp-content/plugins" / Path(source.plugin).name)


def activate(wp: WP, site: Site) -> None:
    # The theme comes before the custom plugin, whose setup saves menus against it.
    wp("plugin", "activate", *site.plugins)
    wp("theme", "activate", Path(site.source.theme).name)
    custom = Path(site.source.plugin).name
    said = wp("plugin", "activate", custom)
    active = wp("plugin", "list", "--status=active", "--field=name").split()
    missing = {*site.plugins, custom} - set(active)
    if missing:
        raise BuildError(f"Not active: {', '.join(sorted(missing))}. Active: {', '.join(active)}. WP-CLI said: {said}")
    wp(*site.setup.command)
    wp("rewrite", "flush")


def verify(wp: WP, site: Site) -> None:
    # The setup commands report success even when they stop part way.
    value = wp("option", "get", site.setup.option)
    if value != site.setup.value:
        raise BuildError(f"Setup didn't finish: {site.setup.option} is {value!r}, not {site.setup.value!r}.")

    theme = wp("option", "get", "stylesheet")
    if theme != Path(site.source.theme).name:
        raise BuildError(f"The active theme is {theme!r}, not {Path(site.source.theme).name!r}.")

    version = wp("core", "version")
    if version != site.wordpress:
        raise BuildError(f"WordPress is {version}, not {site.wordpress}.")

    listed = json.loads(wp("plugin", "list", "--fields=name,status,version", "--format=json"))
    plugins = {plugin["name"]: plugin for plugin in listed}
    for slug, wanted in site.plugins.items():
        plugin = plugins.get(slug)
        if not plugin or plugin["status"] != "active" or plugin["version"] != wanted:
            raise BuildError(f"{slug} should be active at {wanted}, but WordPress reports {plugin}.")

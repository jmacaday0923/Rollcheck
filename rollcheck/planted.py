"""Updates a site to plugins that break it on purpose, and fails if Rollcheck misses one."""

from collections.abc import Callable

from .backup import require_copy, restore, restore_files
from .client_report import write_report
from .config import Planted, Site
from .report import annotate
from .shell import WP
from .update import Outcome, UpdateError, back_up_and_update, check_before, packed, update_all


def plant(site: Site, wp: WP, check: Callable[..., dict[str, str]]) -> list[str]:
    if not site.planted:
        raise UpdateError(f"{site.name} has no planted plugins.")
    require_copy(wp)
    for planted in site.planted:
        with packed(planted.healthy.package, planted.plugin) as package:
            wp("plugin", "install", str(package), "--force", "--activate")
        print(f"  planted {planted.plugin} {planted.healthy.to}", flush=True)
    check_before(check)

    check.annotates = False
    # Real updates first. They have to be kept, or undoing everything would pass too.
    outcomes = update_all(site, wp, check, [*site.updates, *(planted.broken for planted in site.planted)])
    write_report(site, outcomes, check.screens, check.report, note=sample_note(site, outcomes[len(site.updates) :]))
    problems = [f"{outcome.plugin} is a good update but was {outcome}" for outcome in outcomes[: len(site.updates)] if not outcome.kept]
    for planted, outcome in zip(site.planted, outcomes[len(site.updates) :], strict=True):
        problems += missed(planted, outcome)
        if planted.changes_database:
            problems += files_alone(site, wp, check, planted)

    for problem in problems:
        annotate(f"{site.name}: {problem}")
        print(f"  MISSED  {problem}", flush=True)
    return problems


def sample_note(site: Site, broken: list[Outcome]) -> str:
    return (
        f"This is a sample. {site.name} is a demo site, and these plugins were made to break it on purpose: "
        f"{', '.join(outcome.title for outcome in broken)}."
    )


def missed(planted: Planted, outcome: Outcome) -> list[str]:
    if outcome.kept:
        return [f"{planted.plugin} breaks the site but was kept"]
    problems = [f"{name} didn't notice {planted.plugin}" for name in planted.breaks if name not in outcome.failures]
    problems += [
        f"{name} should still pass with {planted.plugin}: {outcome.failures[name]}"
        for name in planted.still_passes
        if name in outcome.failures
    ]
    if planted.plugin not in outcome.cause or planted.cause not in outcome.cause:
        problems.append(f"{planted.plugin} was blamed for the wrong thing: {outcome.cause}")
    return problems


def files_alone(site: Site, wp: WP, check: Callable[..., dict[str, str]], planted: Planted) -> list[str]:
    """Undoes the update again without the database, to prove that isn't enough."""
    print(f"{site.name}: {planted.plugin}, putting back the files only", flush=True)
    backup = back_up_and_update(wp, planted.broken)
    restore_files(wp.path, backup)
    failures = check(f"{planted.plugin}-files-only")
    restore(wp, backup)
    unnoticed = [name for name in planted.breaks if name not in failures]
    if unnoticed:
        return [f"{planted.plugin} was fixed by the files alone: {', '.join(unnoticed)} passed"]
    annotate(
        f"{site.name}: putting back only the files of {planted.plugin} leaves {', '.join(failures)} broken. "
        "Putting back the database too fixes it.",
        level="notice",
    )
    return []

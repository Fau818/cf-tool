"""cf contests' menu: the contests found, then what to do with the one picked,
each action beside the command that does the same (so the menu teaches the
commands). The contests over are narrowed first, by your progress in them.
Esc goes back a level, and leaves from the first."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from cf_tool import contests, ui, views
from cf_tool.codeforces.pages import Contest
from cf_tool.contests import Progress
from cf_tool.workspace import Target

PAST = -1  # the first level's item that lists the contests over

# what the contests over can be narrowed to, once whose progress is known:
# (contests.choose's which, label, what it means, in the color of its progress)
STANDINGS = [
    ("", "All", "", ""),
    ("solved", "Solved", "every problem solved", ui.SUCCESS),
    ("unsolved", "Attempted", "submitted, not all solved", ui.WARNING),
    ("unplayed", "Not attempted", "never submitted", ui.MUTED),
]

Picked = tuple[Contest, "Action"]


@dataclass(frozen=True)
class Action:
    key: str  # get, problems, open, race, virtual
    label: str
    command: str  # what does the same from the command line (a URL for the browser)


def actions(contest: Contest, now: float, host: str) -> list[Action]:
    """What can be done with a contest: get its problems, list them, open
    it; count down to an upcoming one; start a virtual one when it is over."""
    cid = contest.id
    found = [
        Action("get", "Get its problems", f"cf get {cid}"),
        Action("problems", "List its problems", f"cf problems {cid}"),
        Action("open", "Open in the browser", f"cf open {cid}"),
    ]
    at = contests.state(contest, now)
    if at == contests.UPCOMING:
        found.append(Action("race", "Count down, then get", f"cf race {cid}"))
    if at == contests.FINISHED:
        url = Target("contest", str(cid)).virtual_url(host)
        found.append(Action("virtual", "Start a virtual contest in the browser", url))
    return found


def _rows(found: list[Contest], now: float, progress: dict[int, Progress] | None) -> list:
    """A menu row per contest: its number and name, when it is (padded, so
    the notes line up), and your progress in it once it began."""
    whens = [views.contest_when(contest, now) for contest in found]
    width = max(map(len, whens), default=0)
    rows = []
    for contest, when in zip(found, whens):
        note, color = "", ""
        if progress is not None and contests.state(contest, now) != contests.UPCOMING:
            mine = progress.get(contest.id, Progress())
            note, color = mine.text, mine.color
        label = f"{contest.id}  {contest.name}"
        rows.append((ui.row(label, when.ljust(width), note, color), contest.id))
    return rows


def _action(contest: Contest, now: float, host: str) -> Action | None:
    """The action picked for contest; None on Esc."""
    options = actions(contest, now, host)
    try:
        return ui.select(
            f"{contest.id} {contest.name}",
            [(ui.row(action.label, action.command), action) for action in options],
            default=options[0],
        )
    except ui.Canceled:
        return None


def _pick(
    found: list[Contest],
    title: str,
    now: float,
    host: str,
    progress: Callable[[], dict[int, Progress] | None],
) -> Picked | None:
    """A contest of found (filtered as you type), then an action for it;
    None on Esc in the list."""
    if not found:
        ui.plain("No contest matches that.")
        return None
    by_id = {contest.id: contest for contest in found}
    began = any(contests.state(contest, now) != contests.UPCOMING for contest in found)
    rows = _rows(found, now, progress() if began else None)
    last = found[0].id
    while True:
        try:
            last = ui.select(title, rows, default=last, search=True)
        except ui.Canceled:
            return None
        action = _action(by_id[last], now, host)
        if action is not None:
            return by_id[last], action


def _past(
    over: list[Contest],
    who: str,
    now: float,
    host: str,
    progress: Callable[[], dict[int, Progress] | None],
) -> Picked | None:
    """A contest over and an action for it, after a choice of which of them:
    all, those you solved, those you attempted, those you never attempted
    (a choice made only when whose progress is known). None on Esc there."""
    mine = progress()
    if mine is None:
        return _pick(over, f"Past contests · {who}", now, host, progress)
    narrowed = {
        which: contests.choose(over, now, past=True, which=which, progress=mine)
        for which, *_ in STANDINGS
    }
    width = len(str(len(over)))
    rows = [
        (ui.row(label, str(len(narrowed[which])).rjust(width), about, color), which)
        for which, label, about, color in STANDINGS
    ]
    last = ""
    while True:
        try:
            last = ui.select(f"Past contests · {who}", rows, default=last)
        except ui.Canceled:
            return None  # NOTE: Esc: back to the first level
        label = next(label for which, label, *_ in STANDINGS if which == last)
        shown = f"Past contests · {label.lower()} · {who}" if last else f"Past contests · {who}"
        picked = _pick(narrowed[last], shown, now, host, progress)
        if picked is not None:
            return picked


def menu(
    found: list[Contest],
    *,
    now: float,
    host: str,
    who: str,
    progress: Callable[[], dict[int, Progress] | None],
    past: Callable[[], list[Contest]] | None = None,
) -> Picked | None:
    """A contest and what to do with it, picked from found; None when left
    with Esc. progress() gives yours by contest id (None: whose isn't known).
    With past (cf contests alone): found are the contests upcoming and
    running, and the list ends in "Past contests…", which lists past(), all
    of them or those you solved, attempted, or never attempted."""
    title = f"Codeforces contests · {who}"
    if past is None:
        return _pick(found, title, now, host, progress)
    by_id = {contest.id: contest for contest in found}
    running = any(contests.state(contest, now) == contests.RUNNING for contest in found)
    rows: list = _rows(found, now, progress() if running else None)
    if not found:
        rows.append(ui.Heading("No contest is scheduled right now."))
    rows += [ui.Heading(""), ("Past contests…", PAST)]
    last = found[0].id if found else PAST
    while True:
        try:
            last = ui.select(title, rows, default=last)
        except ui.Canceled:
            return None  # NOTE: Esc on the first level: done, quietly
        if last == PAST:
            picked = _past(past(), who, now, host, progress)
        else:
            action = _action(by_id[last], now, host)
            picked = (by_id[last], action) if action is not None else None
        if picked is not None:
            return picked

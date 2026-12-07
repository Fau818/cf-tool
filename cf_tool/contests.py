"""Which contests cf contests lists, and how far you got in each: a contest's
state (upcoming, running, over), its kinds read off its name (div1-div4,
edu, global), words found in its number and name, your progress (problems
solved of how many), and the order they are listed in. Pure functions."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Sequence

from cf_tool import ui
from cf_tool.codeforces.pages import Contest, ProblemsetProblem, Tried

UPCOMING, RUNNING, FINISHED = "upcoming", "running", "finished"

# NOTE: the API has no division; its "type" (CF, ICPC, IOI) is the rules. So
# \     the kinds come from the name, and a contest can be of several: "Div. 1
# \     + Div. 2" is both, while early Educational rounds don't say "Div. 2"
KINDS = {
    **{f"div{n}": re.compile(rf"div\.?\s*{n}(?!\d)", re.IGNORECASE) for n in range(1, 5)},
    "edu": re.compile(r"\beducational\b", re.IGNORECASE),
    "global": re.compile(r"\bglobal round\b", re.IGNORECASE),
}


def state(contest: Contest, now: float) -> str:
    """UPCOMING, RUNNING or FINISHED, by the API's phase. The list is kept
    for half an hour, so a contest it still has before its start whose start
    has passed is running, and one it has running whose end has passed is over."""
    end = contest.start + contest.duration
    if contest.phase == "BEFORE" and contest.start > now:
        return UPCOMING
    if contest.phase in ("BEFORE", "CODING") and end > now:
        return RUNNING
    return FINISHED


def kinds(name: str) -> set[str]:
    """The kinds a contest's name says it is of: {"div1", "div2"}, {"edu"}, ..."""
    return {kind for kind, pattern in KINDS.items() if pattern.search(name)}


def split_tags(tags: Iterable[str]) -> tuple[set[str], set[str]]:
    """-t's values as (those wanted, those avoided: written "!tag")."""
    tags = list(tags)
    wanted = {tag for tag in tags if not tag.startswith("!")}
    return wanted, {tag[1:] for tag in tags if tag.startswith("!")}


def tags_fit(has: set[str], wanted: set[str], avoided: set[str]) -> bool:
    """Whether something with these tags has every tag wanted and none avoided."""
    return wanted <= has and not avoided & has


def has_words(contest: Contest, words: Sequence[str]) -> bool:
    """Whether every word is in the contest's number and name, in any letter case."""
    text = f"{contest.id} {contest.name}".lower()
    return all(word.lower() in text for word in words)


@dataclass(frozen=True)
class Progress:
    """Your problems in a contest: how many solved, of how many (None: not known)."""

    solved: int = 0
    total: int | None = None
    submitted: bool = False

    @property
    def text(self) -> str:
        """3/7, 3/? when the total isn't known, – without a submission."""
        if not self.submitted:
            return "–"
        return f"{self.solved}/{'?' if self.total is None else self.total}"

    @property
    def color(self) -> str:
        """Green: all solved; yellow: some; grey: none."""
        if self.total is not None and self.solved >= self.total > 0:
            return ui.SUCCESS
        return ui.WARNING if self.solved else ui.MUTED

    @property
    def unsolved(self) -> bool:
        """Submitted to, but not all solved (or the total isn't known)."""
        return self.submitted and (self.total is None or self.solved < self.total)

    @property
    def standing(self) -> str:
        """ "solved": every problem solved; "unsolved": submitted to, not all
        solved; "unplayed": never submitted to."""
        if not self.submitted:
            return "unplayed"
        return "unsolved" if self.unsolved else "solved"


def problem_indexes(problems: Iterable[ProblemsetProblem]) -> dict[int, set[str]]:
    """The problemset's problems by contest: {2050: {"A", "B", ...}}."""
    found: dict[int, set[str]] = {}
    for problem in problems:
        found.setdefault(problem.contest_id, set()).add(problem.index)
    return found


def progress_of(tried: dict[int, Tried], indexes: dict[int, set[str]]) -> dict[int, Progress]:
    """Your Progress in each contest you submitted to. Each contest counts on
    its own (a Div. 1 problem solved doesn't solve its Div. 2 twin), solving
    after the contest counts, and only problems the contest has are counted."""
    found = {}
    for contest, mine in tried.items():
        known = indexes.get(contest)
        solved = len(mine.solved & known) if known is not None else len(mine.solved)
        total = len(known) if known is not None else None
        found[contest] = Progress(solved, total, submitted=bool(mine.submitted))
    return found


def _order(contest: Contest, now: float) -> tuple[int, float]:
    """Upcoming soonest first, then running ending soonest first, then the
    contests over, newest first."""
    at = state(contest, now)
    if at == UPCOMING:
        return 0, contest.start
    if at == RUNNING:
        return 1, contest.start + contest.duration
    return 2, -contest.start


def choose(
    contests: Iterable[Contest],
    now: float,
    *,
    words: Sequence[str] = (),
    past: bool = False,
    tags: Sequence[str] = (),
    which: str = "",
    progress: dict[int, Progress] | None = None,
) -> list[Contest]:
    """The contests to list, in order. Every condition must hold:
    - without words or past: those upcoming or running; with words: any
      whose number and name have them all; past, or which: those over
    - tags: of every kind wanted, of none written "!kind"
    - which "unplayed": you never submitted to it; "unsolved": you did, but
      haven't solved every problem; "solved": you solved them all (progress:
      yours, by contest id)"""
    if past or which:
        states = {FINISHED}
    elif words:
        states = {UPCOMING, RUNNING, FINISHED}
    else:
        states = {UPCOMING, RUNNING}
    wanted, avoided = split_tags(tag.lower() for tag in tags)
    mine = progress or {}
    found = [
        c
        for c in contests
        if state(c, now) in states
        and has_words(c, words)
        and tags_fit(kinds(c.name), wanted, avoided)
        and (not which or mine.get(c.id, Progress()).standing == which)
    ]
    return sorted(found, key=lambda c: _order(c, now))

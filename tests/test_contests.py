"""cf contests' logic: kinds read off names, words, states and order, your
progress, and --unplayed / --unsolved."""

import pytest

from cf_tool import contests, ui
from cf_tool.codeforces.pages import Contest, ProblemsetProblem, Tried
from cf_tool.contests import FINISHED, RUNNING, UPCOMING, Progress

NOW = 1_800_000_000
HOUR = 3600


@pytest.mark.parametrize(
    "name,kinds",
    [
        ("Codeforces Round 1062 (Div. 4)", {"div4"}),
        ("Codeforces Round 1000 (Div. 2)", {"div2"}),
        ("Codeforces Round #191 (Div. 2 Only)", {"div2"}),
        ("Codeforces Round #626 (Div.1, based on Moscow Open Olympiad)", {"div1"}),
        ("Codeforces Round 1025 (Div.1 + Div.2)", {"div1", "div2"}),
        ("Codeforces Round #880 (Div. 1 + Div. 2)", {"div1", "div2"}),
        ("Educational Codeforces Round 196 (Rated for Div. 2)", {"edu", "div2"}),
        ("Educational Codeforces Round 1", {"edu"}),  # NOTE: the early ones say no Div. 2
        ("Codeforces Global Round 28", {"global"}),
        ("Codeforces Round (Div. 12)", set()),  # NOTE: Div. 1 is not Div. 12
        ("Codeforces Beta Round #1", set()),
        ("Good Bye 2025", set()),
        ("Kotlin Heroes: Episode 15", set()),
    ],
)
def test_kinds_come_from_the_name(name, kinds):
    assert contests.kinds(name) == kinds


def contest(cid: int, name: str, start: float, phase: str = "FINISHED", length=2 * HOUR):
    return Contest(cid, name, int(start), length, phase)


LIST = [
    contest(2283, "Educational Codeforces Round 196 (Rated for Div. 2)", NOW - 9 * 86400),
    contest(2290, "Codeforces Round 1090 (Div. 2)", NOW - 3 * 86400),
    contest(2289, "Codeforces Round 1090 (Div. 1)", NOW - 3 * 86400),
    contest(2300, "Codeforces Round 1095 (Div. 1 + Div. 2)", NOW + 2 * 86400, "BEFORE"),
    contest(2299, "Codeforces Round (Div. 3)", NOW + HOUR, "BEFORE"),
    contest(2298, "Educational Codeforces Round 197 (Rated for Div. 2)", NOW - HOUR, "CODING"),
    contest(2297, "Kotlin Heroes: Practice 15", NOW - 86400, "CODING", 7 * 86400),
    contest(2296, "Started since the list was read", NOW - 60, "BEFORE"),
    contest(2295, "Over since the list was read", NOW - 3 * HOUR, "CODING"),
    contest(1, "Codeforces Beta Round #1", NOW - 9e8, "PENDING_SYSTEM_TEST"),
]


def ids(found):
    return [c.id for c in found]


def test_states():
    states = {c.id: contests.state(c, NOW) for c in LIST}
    assert states[2300] == UPCOMING and states[2298] == RUNNING and states[2283] == FINISHED
    assert states[2296] == RUNNING  # NOTE: started since the list was read
    assert states[2295] == FINISHED  # NOTE: ended since
    assert states[1] == FINISHED  # NOTE: system testing counts as over


def test_by_default_upcoming_then_running():
    # NOTE: upcoming soonest first, then running ending soonest first
    assert ids(contests.choose(LIST, NOW)) == [2299, 2300, 2298, 2296, 2297]


def test_past_newest_first():
    assert ids(contests.choose(LIST, NOW, past=True)) == [2295, 2290, 2289, 2283, 1]


def test_words_search_every_contest():
    assert ids(contests.choose(LIST, NOW, words=["EDU"])) == [2298, 2283]
    assert ids(contests.choose(LIST, NOW, words=["edu", "196"])) == [2283]
    assert ids(contests.choose(LIST, NOW, words=["1090", "div."])) == [2290, 2289]
    assert ids(contests.choose(LIST, NOW, words=["2289"])) == [2289]  # NOTE: its number
    assert ids(contests.choose(LIST, NOW, words=["round"], past=True)) == [2290, 2289, 2283, 1]
    assert ids(contests.choose(LIST, NOW, words=["over since"])) == [2295]
    assert contests.choose(LIST, NOW, words=["zzzz"]) == []


def test_tags_as_in_cf_pick():
    assert ids(contests.choose(LIST, NOW, past=True, tags=["div2"])) == [2290, 2283]
    assert ids(contests.choose(LIST, NOW, past=True, tags=["div2", "!edu"])) == [2290]
    assert ids(contests.choose(LIST, NOW, tags=["Div1", "div2"])) == [2300]
    assert ids(contests.choose(LIST, NOW, past=True, tags=["!div1", "!div2"])) == [2295, 1]
    assert contests.split_tags(t for t in ["dp", "!math"]) == ({"dp"}, {"math"})


INDEXES = contests.problem_indexes(
    [ProblemsetProblem(2283, i, "", None, ()) for i in "ABCDEFG"]
    + [ProblemsetProblem(2290, i, "", None, ()) for i in "ABCDEF"]
    + [ProblemsetProblem(2289, i, "", None, ()) for i in "ABCDEF"]
)


def test_progress_counts_each_contest_on_its_own():
    tried = {
        2283: Tried({"A", "B", "C"}, {"A", "B", "C", "D"}),
        2290: Tried(set(), {"A"}),
        2289: Tried({"A", "B", "C", "D", "E", "F", "Z"}, {"A"}),  # NOTE: Z isn't 2289's
        2297: Tried({"A"}, {"A", "B"}),  # NOTE: not in the problemset
    }
    progress = contests.progress_of(tried, INDEXES)
    assert progress[2283] == Progress(3, 7, True)
    assert progress[2290] == Progress(0, 6, True)
    assert progress[2289] == Progress(6, 6, True)  # NOTE: never more than its total
    assert progress[2297] == Progress(1, None, True)
    assert 2300 not in progress


@pytest.mark.parametrize(
    "progress,text,color",
    [
        (Progress(7, 7, True), "7/7", ui.SUCCESS),
        (Progress(3, 7, True), "3/7", ui.WARNING),
        (Progress(3, None, True), "3/?", ui.WARNING),
        (Progress(0, 7, True), "0/7", ui.MUTED),
        (Progress(0, None, True), "0/?", ui.MUTED),
        (Progress(), "–", ui.MUTED),
    ],
)
def test_progress_shown(progress, text, color):
    assert (progress.text, progress.color) == (text, color)


def test_unplayed_and_unsolved():
    progress = {
        2283: Progress(3, 7, True),
        2290: Progress(6, 6, True),
        1: Progress(0, None, True),
        2298: Progress(1, 7, True),  # NOTE: running: never listed for these
    }
    unplayed = contests.choose(LIST, NOW, which="unplayed", progress=progress)
    assert ids(unplayed) == [2295, 2289]
    unsolved = contests.choose(LIST, NOW, which="unsolved", progress=progress)
    assert ids(unsolved) == [2283, 1]  # NOTE: 1's total isn't known: a submission counts
    assert ids(contests.choose(LIST, NOW, which="solved", progress=progress)) == [2290]
    standings = [p.standing for p in (Progress(7, 7, True), Progress(0, 7, True), Progress())]
    assert standings == ["solved", "unsolved", "unplayed"]
    assert Progress(3, None, True).standing == "unsolved"  # NOTE: not known to be all
    assert ids(contests.choose(LIST, NOW, which="unsolved", tags=["edu"], progress=progress)) == [
        2283
    ]

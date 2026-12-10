"""ui.select: headings between groups, in the menu and in the typed fallback."""

import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
import questionary
from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.output import DummyOutput
from questionary.prompts.common import InquirerControl

from cf_tool import ui

CHOICES = [("a.cpp", "a"), ("b.cpp", "b"), ui.Heading("── other files ──"), ("c.cpp", "c")]


def test_without_a_terminal_lines_are_not_cut_at_80(monkeypatch):
    piped = SimpleNamespace(isatty=lambda: False)
    for name in ("stdin", "stdout", "stderr"):
        monkeypatch.setattr(ui.sys, name, piped)
    monkeypatch.delenv("COLUMNS", raising=False)
    assert ui._width() == ui.WIDE
    monkeypatch.setenv("COLUMNS", "100")
    assert ui._width() is None  # NOTE: Rich reads COLUMNS itself
    monkeypatch.delenv("COLUMNS")
    monkeypatch.setattr(ui.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    assert ui._width() is None  # NOTE: a terminal tells the width


def test_fallback_numbers_only_the_choices(monkeypatch, capsys):
    monkeypatch.setattr(ui, "interactive", lambda: False)
    monkeypatch.setattr(ui, "choose_index", lambda n, default: n - 1)  # NOTE: the last of n
    assert ui.select("Which file?", CHOICES) == "c"
    lines = capsys.readouterr().out.splitlines()
    assert lines[1:] == ["  1) a.cpp", "  2) b.cpp", "     ── other files ──", "  3) c.cpp"]


def test_fallback_enter_takes_the_default(monkeypatch):
    monkeypatch.setattr(ui, "interactive", lambda: False)
    answers = iter(["", "9", "2"])
    monkeypatch.setattr("builtins.input", lambda: next(answers))
    assert ui.select("Which file?", CHOICES, default="b") == "b"
    assert ui.select("Which file?", CHOICES) == "b"  # NOTE: 9 is no choice, then 2


DEFAULT = object()


def fake_questionary(monkeypatch, answer=DEFAULT):
    """questionary.select stand-in: records its arguments; asking it gives
    answer, or the default."""
    calls = []

    class Question:
        def __init__(self, kwargs):
            self.kwargs = kwargs
            self.application = SimpleNamespace(
                layout=SimpleNamespace(find_all_controls=list), key_bindings=KeyBindings()
            )

        def unsafe_ask(self):
            return self.kwargs["default"] if answer is DEFAULT else answer

    def select(message, **kwargs):
        calls.append(kwargs)
        return Question(kwargs)

    monkeypatch.setattr(ui, "interactive", lambda: True)
    monkeypatch.setattr(questionary, "select", select)
    return calls


def test_menu_shows_headings_as_separators(monkeypatch):
    calls = fake_questionary(monkeypatch)
    assert ui.select("Which file?", CHOICES, default="a") == "a"
    shown = calls[0]["choices"]
    assert isinstance(shown[2], questionary.Separator) and shown[2].title == "── other files ──"
    assert [c.value for c in shown if not isinstance(c, questionary.Separator)] == ["a", "b", "c"]
    assert calls[0]["use_shortcuts"] is True


def test_headings_do_not_count_as_shortcuts(monkeypatch):
    calls = fake_questionary(monkeypatch)
    choices = [(str(i), i) for i in range(ui.MAX_SHORTCUTS)]
    ui.select("Which?", choices[:1] + [ui.Heading("--")] + choices[1:], default=0)
    assert calls[0]["use_shortcuts"] is True
    assert calls[0]["use_jk_keys"] is False  # j and k are shortcuts of items 20 and 21


def test_filtering_drops_the_headings(monkeypatch):
    calls = fake_questionary(monkeypatch)
    ui.select("Which file?", CHOICES, default="a", search=True)
    assert not any(isinstance(c, questionary.Separator) for c in calls[0]["choices"])
    assert calls[0]["use_search_filter"] is True and calls[0]["use_shortcuts"] is False


def run_menu(monkeypatch, keys: str, choices=CHOICES, **kwargs):
    """ui.select in a real (headless) questionary prompt fed with keys:
    (answer, the prompt's InquirerControl)."""
    made = []
    real_select = questionary.select

    def select(*args, **kw):
        made.append(real_select(*args, **kw))
        return made[-1]

    monkeypatch.setattr(ui, "interactive", lambda: True)
    monkeypatch.setattr(questionary, "select", select)
    with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
        pipe.send_text(keys)
        answer = ui.select("Which file?", choices, **kwargs)
    controls = made[0].application.layout.find_all_controls()
    return answer, next(c for c in controls if isinstance(c, InquirerControl))


def test_the_default_is_where_the_pointer_starts_not_a_painted_bar(monkeypatch):
    answer, control = run_menu(monkeypatch, "\r", default="b")
    assert answer == "b"
    assert control.selected_options == []  # questionary would paint it reverse-video
    styles = {style for style, _ in control._get_choice_tokens()}
    assert "class:selected" not in styles and "class:highlighted" in styles


def test_number_keys_pick_across_a_heading(monkeypatch):
    answer, _ = run_menu(monkeypatch, "3\r", default="a")
    assert answer == "c"  # the heading takes no number


@pytest.mark.parametrize("keys", ["\x1b", "\x1b\r"])
def test_escape_cancels(monkeypatch, keys):
    with pytest.raises(ui.Canceled):  # NOTE: Esc+Enter used to answer "" (Meta-Enter)
        run_menu(monkeypatch, keys, default="a")


CONTESTS = [
    (ui.row("2293  Educational Codeforces Round 197", "Dec 1 2026", "–"), 2293),
    (ui.row("2283  Educational Codeforces Round 196 (Rated for Div. 2)", "Nov 20 2026"), 2283),
    (ui.row("2290  Codeforces Round 1090 (Div. 2)", "3 days ago", "2/7"), 2290),
]


@pytest.mark.parametrize(
    "keys,picked",
    [
        ("edu 196\r", 2283),  # NOTE: every word, anywhere in the label
        ("196 EDU\r", 2283),
        ("div 2\x1b[B\r", 2290),  # NOTE: the second of two left
        ("2290\r", 2290),
    ],
)
def test_typing_filters_by_every_word(monkeypatch, keys, picked):
    answer, _ = run_menu(monkeypatch, keys, choices=CONTESTS, search=True)
    assert answer == picked


@pytest.mark.parametrize("typed", ["zzzz", "ago", "2/7", "2026"])
def test_nothing_matching_leaves_nothing_to_pick(monkeypatch, typed):
    # NOTE: only labels count (not a row's value or note); with no item
    # \     left, Enter picks nothing (Esc then cancels)
    with pytest.raises(ui.Canceled):
        run_menu(monkeypatch, typed + "\r\x1b[A\x1b[B\r\x1b", choices=CONTESTS, search=True)


def test_questionary_still_filters_the_way_select_relies_on():
    # NOTE: select(search=True) swaps in its own filter for InquirerControl's;
    # \     a questionary that reworks these makes this fail, not the menu
    assert isinstance(InquirerControl.__dict__.get("filtered_choices"), property)
    for name in ("choice_count", "get_pointed_at", "select_next", "select_previous"):
        assert name in InquirerControl.__dict__, name
    control = InquirerControl([questionary.Choice("a b", 1)])
    assert hasattr(control, "search_filter") and hasattr(control, "found_in_search")


def test_an_answer_that_is_no_item_is_a_cancel(monkeypatch):
    fake_questionary(monkeypatch, answer="")
    with pytest.raises(ui.Canceled):
        ui.select("Which file?", CHOICES, default="a")


def test_escape_cancels_typing_too(monkeypatch):
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    monkeypatch.setattr(ui, "interactive", lambda: True)
    with create_pipe_input() as inp:
        inp.send_text("abc\x1b")
        with create_app_session(input=inp, output=DummyOutput()):
            with pytest.raises(ui.Canceled):
                ui.text("Proxy:")


def test_rows_line_up(monkeypatch, capsys):
    monkeypatch.setattr(ui, "interactive", lambda: False)
    monkeypatch.setattr(ui, "choose_index", lambda n, default: default)
    rows = [
        (ui.row("Compiler", "GCC 14", "recommended"), "a"),
        (ui.row("Starter code", "built-in"), "b"),
    ]
    assert ui.select("Settings", rows) == "a"
    lines = capsys.readouterr().out.splitlines()
    assert lines[1:] == [
        "  1) Compiler       GCC 14  (recommended)",
        "  2) Starter code   built-in",
    ]


PROGRESS = [
    (ui.row("2293", "Dec 1", "7/7", ui.SUCCESS), 1),
    (ui.row("2283", "Nov 20", "3/7", ui.WARNING), 2),
    (ui.row("2290", "Nov 1", "–", ui.MUTED), 3),
    (ui.row("Compiler", "GCC 14", "recommended"), 4),
]


def test_a_row_s_note_takes_its_own_color(monkeypatch):
    _, control = run_menu(monkeypatch, "\r", choices=PROGRESS, default=1)
    notes = {text.strip(): style for style, text in control.text() if text.startswith("  ")}
    assert notes["3/7"] == f"fg:{ui.WARNING}" and notes["–"] == f"fg:{ui.MUTED}"
    assert notes["recommended"] == "class:note"  # NOTE: green, as before


def test_a_row_s_note_color_is_not_text_off_a_terminal(monkeypatch, capsys):
    monkeypatch.setattr(ui, "interactive", lambda: False)
    monkeypatch.setattr(ui, "choose_index", lambda n, default: default)
    assert ui.select("Contests", PROGRESS) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[1:] == [
        "  1) 2293       Dec 1  (7/7)",
        "  2) 2283       Nov 20  (3/7)",
        "  3) 2290       Nov 1  (–)",
        "  4) Compiler   GCC 14  (recommended)",
    ]


def test_a_label_too_long_for_the_line_is_cut_but_still_found(monkeypatch):
    from rich.console import Console

    monkeypatch.setattr(ui, "console", Console(width=60))
    name = "2268  Codeforces Round 1060 (Div. 1 + Div. 2, based on a long olympiad name)"
    rows = [(ui.row("4  Codeforces Beta Round #4", "Jan 1 2010", "1/3"), 4)] + [
        (ui.row(name, "Nov 3 2026", "0/8"), 2268)
    ]
    laid = [label.split("\x1f")[0] for label in ui._laid_out([label for label, _ in rows])]
    assert laid[1].endswith("…") and len(laid[0]) == len(laid[1]) == 60 - 15 - 10
    answer, control = run_menu(monkeypatch, "olympiad\r", choices=rows, search=True)
    assert answer == 2268  # NOTE: typing searches the whole label
    assert control.get_pointed_at().title == name  # NOTE: the answer line shows it whole


def test_settings_fit_on_80_columns_uncut(monkeypatch):
    from rich.console import Console

    monkeypatch.setattr(ui, "console", Console(width=80))
    rows = [
        ui.row("Language for new problems", "C++"),
        ui.row("Submitted as", "GNU G++20 13.2 (64 bit, winlibs)", "recommended"),
    ]
    assert "…" not in "".join(ui._laid_out(rows))  # NOTE: the whole line is 80 wide


def test_marks_survive_an_output_without_them():
    # NOTE: Windows writes to a pipe in its code page (cp1252 has no ✓)
    code = "from cf_tool import ui; ui.success('done')"
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, env=env)
    assert done.returncode == 0 and "✓ done".encode() in done.stdout, done.stderr

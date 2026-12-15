"""Windows UI flows (save_set / save_set_as / restart_live) against a FAKE
win_ui - no real windows are touched. Runs on any OS."""
import os

import pytest

from ableton_mcp_max import server
from ableton_mcp_max.export_utils import clean_render_name, strip_menu_check, \
    choose_menu_item
from ableton_mcp_max.save_utils import clean_set_name

NOSLEEP = lambda s: None
EXE = r"C:\ProgramData\Ableton\Live 12 Suite\Program\Ableton Live 12 Suite.exe"


class FakeWin:
    LIVE_WINDOW_CLASS = "Ableton Live Window Class"
    IDOK, IDCANCEL, IDYES = 1, 2, 6

    def __init__(self, title="Untitled - Ableton Live 12 Suite", folder=""):
        self.pid = 4242
        self.main = 100
        self.title = title
        self.folder = folder
        self.dialog = None              # (hwnd, title) of an open dialog
        self.alive = True
        self.calls = []
        self.on_menu = {}               # item -> callable
        self.on_save = None             # name -> None
        self.on_close = None

    # process
    def listening_pid(self, port):
        return self.pid if self.alive else None

    def process_image(self, pid):
        return EXE

    def pid_alive(self, pid):
        return self.alive

    def launch(self, exe):
        self.calls.append(("launch", exe))
        self.alive = True

    # windows
    def main_window(self, pid):
        return self.main if self.alive and self.title is not None else None

    def window_title(self, hwnd):
        return self.title or ""

    def windows(self, pid):
        out = [(self.main, self.title, self.LIVE_WINDOW_CLASS)] if self.title else []
        if self.dialog:
            out.append((self.dialog[0], self.dialog[1], "#32770"))
        return out

    def find_window(self, pid, title):
        if self.dialog and self.dialog[1] == title:
            return self.dialog[0]
        return None

    def dialogs(self, pid):
        return [self.dialog] if self.dialog else []

    def close(self, hwnd):
        self.calls.append(("close", hwnd))
        if self.on_close:
            self.on_close()
        return True

    def post_menu(self, hwnd, top, item):
        self.calls.append(("menu", top, item))
        if item in self.on_menu:
            self.on_menu[item]()

    # file dialog
    def file_dialog_folder(self, dlg):
        return self.folder

    def file_dialog_save(self, dlg, name):
        self.calls.append(("type_save", name))
        if self.on_save:
            self.on_save(name)

    def dialog_click(self, dlg, ctrl):
        self.calls.append(("click", ctrl))
        self.dialog = None
        return True


@pytest.fixture
def fake(monkeypatch, windows_flow):
    f = FakeWin()
    monkeypatch.setattr(server, "_win", f, raising=False)
    monkeypatch.setattr(server, "_win_prompt", lambda pid: (None, {}))
    monkeypatch.setattr(server, "_win_confirm_overwrite", lambda pid: False)
    monkeypatch.setattr(server, "_SAVED_SET_PATHS", {})
    return f


# --- save_set_as -------------------------------------------------------------

def test_save_as_types_name_and_reports_exact_path(fake, tmp_path):
    fake.folder = str(tmp_path)
    (tmp_path / "Song A.als").write_bytes(b"x")
    fake.on_menu["Save Live Set As..."] = lambda: setattr(
        fake, "dialog", (500, "Save Live Set As:"))

    def saved(name):
        fake.dialog = None
        fake.title = "%s - Ableton Live 12 Suite" % name
    fake.on_save = saved

    out = server._save_as_impl("Song A", sleep=NOSLEEP)
    assert out["saved"] is True
    assert out["path"] == os.path.join(str(tmp_path), "Song A.als")
    assert ("type_save", "Song A") in fake.calls
    assert server._SAVED_SET_PATHS["Song A"] == out["path"]


def test_save_as_finds_project_wrapped_file(fake, tmp_path):
    fake.folder = str(tmp_path)
    proj = tmp_path / "B Project"
    proj.mkdir()
    (proj / "B.als").write_bytes(b"x")
    fake.on_menu["Save Live Set As..."] = lambda: setattr(
        fake, "dialog", (500, "Save Live Set As:"))
    fake.on_save = lambda n: (setattr(fake, "dialog", None),
                              setattr(fake, "title", n + " - Ableton Live 12 Suite"))
    out = server._save_as_impl("B", sleep=NOSLEEP)
    assert out["path"] == str(proj / "B.als")


def test_save_as_no_dialog_is_an_error(fake):
    out = server._save_as_impl("X", sleep=NOSLEEP)
    assert out["saved"] is False and "did not appear" in out["error"]
    assert not any(c[0] == "type_save" for c in fake.calls)


def test_save_as_title_never_settles_cancels_dialog(fake):
    fake.on_menu["Save Live Set As..."] = lambda: setattr(
        fake, "dialog", (500, "Save Live Set As:"))
    out = server._save_as_impl("Y", sleep=NOSLEEP)       # on_save does nothing
    assert out["saved"] is False
    assert ("click", FakeWin.IDCANCEL) in fake.calls


def test_save_as_rejects_windows_illegal_names(fake):
    for bad in ("a*b", "a?b", 'a"b', "a<b", "a|b"):
        with pytest.raises(ValueError):
            server._save_as_impl(bad, sleep=NOSLEEP)
    assert fake.calls == []


# --- save_set ------------------------------------------------------------------

def test_save_set_untitled_errors_without_touching_live(fake):
    fake.title = "Untitled* - Ableton Live 12 Suite"
    out = server._save_set_impl(sleep=NOSLEEP)
    assert out["saved"] is False and out["untitled"] is True
    assert fake.calls == []


def test_save_set_unreadable_title_is_not_reported_as_untitled(fake):
    # The main window is there but its title reads back empty. That is not an
    # untitled set (Live titles that "Untitled"), and nothing is sent to Live.
    fake.title = ""
    out = server._save_set_impl(sleep=NOSLEEP)
    assert out["saved"] is False and out["title_unreadable"] is True
    assert "untitled" not in out
    assert "untitled" not in out["error"].lower()
    assert "main window" in out["error"]
    assert "Accessibility" not in out["error"]      # a macOS-only cause
    assert fake.calls == []


def test_als_tools_tell_unreadable_from_untitled(fake):
    fake.title = ""
    with pytest.raises(RuntimeError) as e:
        server._serum_fx_resolve_path(None, None)
    assert "window title" in str(e.value)
    assert "untitled" not in str(e.value).lower()
    assert "Accessibility" not in str(e.value)

    fake.title = "Untitled* - Ableton Live 12 Suite"
    with pytest.raises(ValueError, match="untitled"):
        server._serum_fx_resolve_path(None, None)


def test_als_tools_report_no_live_as_unreadable_not_untitled(fake):
    fake.alive = False                  # no Live on the port: title reads ""
    with pytest.raises(RuntimeError, match="window title"):
        server._serum_fx_resolve_path(None, None)


def test_save_set_titled_saves_in_place(fake):
    fake.title = "Song* - Ableton Live 12 Suite"
    fake.on_menu["Save Live Set"] = lambda: setattr(
        fake, "title", "Song - Ableton Live 12 Suite")
    out = server._save_set_impl(sleep=NOSLEEP)
    assert out == {"app": EXE, "saved": True, "title": "Song"}
    assert ("menu", "File", "Save Live Set") in fake.calls


def test_save_set_unexpected_dialog_is_cancelled(fake):
    fake.title = "Song* - Ableton Live 12 Suite"
    fake.on_menu["Save Live Set"] = lambda: setattr(
        fake, "dialog", (500, "Save Live Set As:"))
    out = server._save_set_impl(sleep=NOSLEEP)
    assert out["saved"] is False and "untitled" in out["error"]
    assert ("click", FakeWin.IDCANCEL) in fake.calls


def test_save_set_with_name_routes_to_save_as(fake, monkeypatch):
    seen = []
    monkeypatch.setattr(server, "_win_save_as_impl",
                        lambda name, sleep=None: seen.append(name) or {"saved": True})
    server._save_set_impl(name="New", sleep=NOSLEEP)
    assert seen == ["New"]


# --- restart_live ---------------------------------------------------------------

def test_restart_refuses_to_save_a_dirty_untitled_set(fake):
    fake.title = "Untitled* - Ableton Live 12 Suite"
    out = server._restart_live_impl(save="save", sleep=NOSLEEP)
    assert out["quit"] is False and "save_set_as" in out["error"]
    assert not any(c[0] == "close" for c in fake.calls)


def test_restart_discard_answers_no_and_relaunches(fake, monkeypatch):
    fake.title = "Song* - Ableton Live 12 Suite"
    pressed = []
    state = {"prompt": False}
    fake.on_close = lambda: state.update(prompt=True)
    monkeypatch.setattr(server, "_win_prompt", lambda pid: (
        (700, {"Yes": "y", "No": "n", "Cancel": "c"}) if state["prompt"] else (None, {})))

    def press(buttons, name):
        pressed.append(name)
        state["prompt"] = False
        fake.alive = False
        fake.title = None
    monkeypatch.setattr(server, "_win_press_prompt", press)

    out = server._restart_live_impl(save="discard", sleep=NOSLEEP)
    assert pressed == ["No"]
    assert out["was_dirty"] is True and out["quit"] is True
    assert out["relaunched"] is True and out["surface_up"] is True
    assert ("launch", EXE) in fake.calls


def test_restart_save_answers_yes(fake, monkeypatch):
    fake.title = "Song* - Ableton Live 12 Suite"
    pressed = []
    monkeypatch.setattr(server, "_win_prompt",
                        lambda pid: (700, {"Yes": 1, "No": 2}) if fake.alive else (None, {}))

    def press(buttons, name):
        pressed.append(name)
        fake.alive = False
        fake.title = None
    monkeypatch.setattr(server, "_win_press_prompt", press)
    out = server._restart_live_impl(save="save", relaunch=False, sleep=NOSLEEP)
    assert pressed == ["Yes"] and out["quit"] is True
    assert "relaunched" not in out


def test_restart_stuck_exit_is_reported_and_not_relaunched(fake):
    fake.title = "Song - Ableton Live 12 Suite"

    def closes_window_but_hangs():
        fake.title = None           # window gone, process still alive
    fake.on_close = closes_window_but_hangs
    out = server._restart_live_impl(save="discard", sleep=NOSLEEP)
    assert out["quit"] is False and "still exiting" in out["error"]
    assert not any(c[0] == "launch" for c in fake.calls)


def test_restart_runs_hook_after_exit_before_launch(fake):
    fake.title = "Song - Ableton Live 12 Suite"
    order = []

    def gone():
        fake.alive = False
        fake.title = None
    fake.on_close = gone

    def hook():
        order.append(("hook", fake.alive))
        return {"wrote": True}
    out = server._restart_live_impl(save="save", sleep=NOSLEEP,
                                    before_relaunch=hook)
    assert order == [("hook", False)]              # ran while Live was closed
    assert out["before_relaunch"] == {"wrote": True}
    assert fake.calls.index(("launch", EXE)) > fake.calls.index(("close", 100))


def test_restart_hook_failure_still_relaunches(fake):
    fake.title = "Song - Ableton Live 12 Suite"
    fake.on_close = lambda: (setattr(fake, "alive", False), setattr(fake, "title", None))

    def boom():
        raise ValueError("layout not recognized")
    out = server._restart_live_impl(save="save", sleep=NOSLEEP, before_relaunch=boom)
    assert out["before_relaunch_error"] == "layout not recognized"
    assert out["relaunched"] is True and ("launch", EXE) in fake.calls


def test_restart_hook_skipped_when_live_does_not_quit(fake):
    fake.title = "Song - Ableton Live 12 Suite"
    fake.on_close = lambda: setattr(fake, "title", None)     # hangs in exit
    out = server._restart_live_impl(save="save", sleep=NOSLEEP,
                                    before_relaunch=lambda: pytest.fail("ran"))
    assert out["quit"] is False and "before_relaunch" not in out


def test_restart_bad_policy(fake):
    with pytest.raises(ValueError):
        server._restart_live_impl(save="maybe", sleep=NOSLEEP)


def test_no_live_raises(fake):
    fake.alive = False
    with pytest.raises(RuntimeError):
        server._save_as_impl("x", sleep=NOSLEEP)


# --- other Live windows open (Settings, plugin editors) ---------------------------

def test_render_finished_ignores_windows_open_before_render(fake, monkeypatch):
    monkeypatch.setattr(server, "_live_window_exists", lambda t: False)
    handles = {"now": {100, 300}}                 # 300 = a plugin editor
    monkeypatch.setattr(server, "_live_window_handles", lambda: handles["now"])
    baseline = {100, 300}
    assert server._render_finished(baseline) is True
    handles["now"] = {100, 300, 900}              # a render progress box
    assert server._render_finished(baseline) is False


@pytest.mark.skipif(not server.plat.is_windows(__import__("sys").platform),
                    reason="win_ui loads user32 (Windows only)")
def test_main_window_is_the_one_with_the_menu_bar(monkeypatch):
    from types import SimpleNamespace
    from ableton_mcp_max import win_ui
    cls = win_ui.LIVE_WINDOW_CLASS
    monkeypatch.setattr(win_ui, "windows", lambda pid: [
        (7, "Settings", cls), (8, "", cls), (9, "Song - Ableton Live 12 Suite", cls)])
    monkeypatch.setattr(win_ui, "user32", SimpleNamespace(GetMenu=lambda h: h == 9))
    assert win_ui.main_window(1) == 9
    # no menu readable: fall back to the title suffix, never 'first window'
    monkeypatch.setattr(win_ui, "user32", SimpleNamespace(GetMenu=lambda h: 0))
    assert win_ui.main_window(1) == 9


# --- pure name / menu helpers -----------------------------------------------------

def test_clean_names_default_is_macos_rule():
    assert clean_set_name("a*b") == "a*b"            # legal on macOS
    assert clean_render_name("a?b") == "a?b"
    with pytest.raises(ValueError):
        clean_set_name("a*b", illegal='\\/:*?"<>|')
    with pytest.raises(ValueError):
        clean_render_name("a?b", illegal='\\/:*?"<>|')


def test_strip_menu_check_windows_suffix():
    assert strip_menu_check("WAV, checked") == "WAV"
    assert choose_menu_item(["WAV, checked", "AIFF"], "WAV") == "WAV, checked"
    assert choose_menu_item(["Main, checked"], "Master") == "Main, checked"


# --- answer_live_prompt / startup recovery prompt ----------------------------

def _prompt_fixture(fake, monkeypatch, buttons, dismiss_on):
    """A Live prompt (on a process the port cannot see) that goes away when
    one of `dismiss_on` methods is used. Returns the recorded actions."""
    state = {"open": True}
    actions = []
    fake.live_pids = lambda prefix="Ableton Live": [9999]
    fake.click_point = lambda x, y: actions.append(("click", x, y))
    monkeypatch.setattr(server, "_win_prompt",
                        lambda pid: (700, dict(buttons)) if state["open"] else (None, {}))

    def press(btns, name):
        actions.append(("invoke", name))
        if "invoke" in dismiss_on:
            state["open"] = False
    monkeypatch.setattr(server, "_win_press_prompt", press)

    def click(btns, name):
        actions.append(("click", name))
        if "click" in dismiss_on:
            state["open"] = False
        return True
    monkeypatch.setattr(server, "_win_click_prompt", click)
    return actions, state


def test_answer_prompt_reports_without_pressing(fake, monkeypatch):
    actions, _ = _prompt_fixture(fake, monkeypatch, {"Yes": 1, "No": 2}, {"invoke"})
    out = server._win_answer_prompt_impl(sleep=NOSLEEP)
    assert out == {"found": True, "pid": 9999, "buttons": ["No", "Yes"]}
    assert actions == []


def test_answer_prompt_no_prompt(fake, monkeypatch):
    fake.live_pids = lambda prefix="Ableton Live": [9999]
    out = server._win_answer_prompt_impl(answer="No", wait=1.0, sleep=NOSLEEP)
    assert out == {"found": False, "buttons": []}


def test_answer_prompt_invoke_dismisses(fake, monkeypatch):
    actions, _ = _prompt_fixture(fake, monkeypatch, {"Yes": 1, "No": 2}, {"invoke"})
    out = server._win_answer_prompt_impl(answer="No", sleep=NOSLEEP)
    assert out["dismissed"] is True and out["method"] == "invoke"
    assert actions == [("invoke", "No")]


def test_answer_prompt_falls_back_to_click(fake, monkeypatch):
    actions, _ = _prompt_fixture(fake, monkeypatch, {"Yes": 1, "No": 2}, {"click"})
    out = server._win_answer_prompt_impl(answer="No", sleep=NOSLEEP)
    assert out["dismissed"] is True and out["method"] == "click"
    assert actions == [("invoke", "No"), ("click", "No")]


def test_answer_prompt_reports_a_prompt_that_will_not_close(fake, monkeypatch):
    actions, _ = _prompt_fixture(fake, monkeypatch, {"Yes": 1, "No": 2}, set())
    out = server._win_answer_prompt_impl(answer="No", sleep=NOSLEEP)
    assert out["dismissed"] is False and "by hand" in out["error"]
    assert actions == [("invoke", "No"), ("click", "No")]


def test_answer_prompt_unknown_button(fake, monkeypatch):
    _prompt_fixture(fake, monkeypatch, {"OK": 1}, {"invoke"})
    with pytest.raises(ValueError, match="no 'No' button"):
        server._win_answer_prompt_impl(answer="No", sleep=NOSLEEP)


def test_restart_relaunch_answers_recovery_prompt(fake, monkeypatch):
    """After relaunch Live may ask 'recover your work?' before binding the
    port: the relaunch wait answers it (No) and then sees the port come up."""
    fake.title = "Song - Ableton Live 12 Suite"
    fake.on_close = lambda: (setattr(fake, "alive", False), setattr(fake, "title", None))
    state = {"prompt": False, "port": False}
    pressed = []

    def launch(exe):
        fake.calls.append(("launch", exe))
        state["prompt"] = True             # Live is up, sitting on the prompt
    fake.launch = launch
    fake.live_pids = lambda prefix="Ableton Live": [4343]
    monkeypatch.setattr(server, "_port_listening", lambda port=9877: state["port"])
    monkeypatch.setattr(server, "_win_prompt", lambda pid: (
        (700, {"Yes": 1, "No": 2}) if (pid == 4343 and state["prompt"]) else (None, {})))

    def press(buttons, name):
        pressed.append(name)
        state["prompt"] = False
        state["port"] = True
    monkeypatch.setattr(server, "_win_press_prompt", press)

    out = server._restart_live_impl(save="discard", sleep=NOSLEEP)
    assert out["quit"] is True and out["surface_up"] is True
    assert out["startup_prompt"] == {"buttons": ["No", "Yes"], "answered": "No",
                                     "dismissed": True, "method": "invoke"}
    assert pressed == ["No"]

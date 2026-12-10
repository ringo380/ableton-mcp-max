"""install / uninstall / status. Everything runs against temp folders: no real
Live install, no real Claude Code registration, no real home directory."""
import os
import types

import pytest

from ableton_mcp_max import installer as ins

MAC, WIN = "darwin", "win32"
OURS = "LISTENER_BUFFER_MAX = 512\n# our script\n"
THEIRS = "# AbletonMCP/init.py\nDEFAULT_PORT = 9877\n"


def _live(tmp_path, platform, name=None):
    """A fake Live install with an empty MIDI Remote Scripts folder."""
    root = tmp_path / (name or ("Ableton Live 12 Suite.app" if platform == MAC
                                else "Live 12 Suite"))
    os.makedirs(ins.scripts_dir(str(root), platform))
    return str(root)


@pytest.fixture
def src(tmp_path):
    p = tmp_path / "repo" / "remote_script" / "AbletonMCP" / "__init__.py"
    p.parent.mkdir(parents=True)
    p.write_text(OURS)
    return str(p)


def _no_sudo(*a):
    pytest.fail("sudo must not be used for a writable folder")


@pytest.mark.parametrize("platform", [MAC, WIN])
def test_install_then_rerun_changes_nothing(tmp_path, src, platform):
    live = _live(tmp_path, platform)
    backups = str(tmp_path / "bk")
    r = ins.install_script(live, platform, src, backups, sudo_copy=_no_sudo)
    assert r["action"] == "installed"
    dest = os.path.join(r["target"], "__init__.py")
    assert open(dest).read() == OURS
    assert r["target"].endswith(os.path.join("MIDI Remote Scripts", "AbletonMCP"))
    # identical re-run: no copy, no backup
    r2 = ins.install_script(live, platform, src, backups, sudo_copy=_no_sudo)
    assert r2["action"] == "unchanged" and "backup" not in r2
    assert not os.path.exists(backups)


def test_install_over_another_version_backs_it_up_outside_the_scripts_folder(tmp_path, src):
    live = _live(tmp_path, MAC)
    target = os.path.join(ins.scripts_dir(live, MAC), "AbletonMCP")
    os.makedirs(os.path.join(target, "__pycache__"))
    with open(os.path.join(target, "__init__.py"), "w") as f:
        f.write(THEIRS)
    backups = str(tmp_path / "bk")
    r = ins.install_script(live, MAC, src, backups, sudo_copy=_no_sudo)
    assert r["action"] == "updated"
    assert open(os.path.join(r["backup"], "__init__.py")).read() == THEIRS
    assert not r["backup"].startswith(ins.scripts_dir(live, MAC))
    assert not os.path.exists(os.path.join(target, "__pycache__"))   # stale bytecode gone
    assert os.listdir(ins.scripts_dir(live, MAC)) == ["AbletonMCP"]  # nothing Live would import


def test_install_falls_back_to_sudo_only_on_permission_error(tmp_path, src, monkeypatch):
    live = _live(tmp_path, MAC)
    used = []

    def deny(*a, **k):
        raise PermissionError("read-only bundle")
    monkeypatch.setattr(ins.shutil, "copyfile", deny)

    def fake_sudo(s, target):
        used.append(target)
        os.makedirs(target, exist_ok=True)
        with open(s) as a, open(os.path.join(target, "__init__.py"), "w") as b:
            b.write(a.read())
    r = ins.install_script(live, MAC, src, str(tmp_path / "bk"), sudo_copy=fake_sudo)
    assert used == [r["target"]] and r["used_sudo"] is True


def test_install_reports_a_copy_that_did_not_land(tmp_path, src, monkeypatch):
    """A sandboxed copy into ProgramData once printed success and wrote
    nothing; the result must be checked, not assumed."""
    live = _live(tmp_path, WIN)
    monkeypatch.setattr(ins.shutil, "copyfile", lambda a, b: None)
    with pytest.raises(OSError, match="did not land"):
        ins.install_script(live, WIN, src, str(tmp_path / "bk"))


def test_uninstall_removes_ours_and_reports_absent_after(tmp_path, src):
    live = _live(tmp_path, WIN)
    ins.install_script(live, WIN, src, str(tmp_path / "bk"))
    assert ins.uninstall_script(live, WIN)["action"] == "removed"
    assert os.listdir(ins.scripts_dir(live, WIN)) == []
    assert ins.uninstall_script(live, WIN)["action"] == "absent"


def test_uninstall_keeps_another_projects_script_unless_forced(tmp_path):
    live = _live(tmp_path, MAC)
    target = os.path.join(ins.scripts_dir(live, MAC), "AbletonMCP")
    os.makedirs(target)
    with open(os.path.join(target, "__init__.py"), "w") as f:
        f.write(THEIRS)
    assert ins.uninstall_script(live, MAC)["action"] == "skipped_not_ours"
    assert os.path.isdir(target)
    assert ins.uninstall_script(live, MAC, force=True)["action"] == "removed"


def test_uninstall_leaves_neighbouring_scripts_alone(tmp_path, src):
    live = _live(tmp_path, MAC)
    other = os.path.join(ins.scripts_dir(live, MAC), "Push2")
    os.makedirs(other)
    ins.install_script(live, MAC, src, str(tmp_path / "bk"))
    ins.uninstall_script(live, MAC)
    assert os.listdir(ins.scripts_dir(live, MAC)) == ["Push2"]


@pytest.mark.parametrize("bad", ["", "   ", None])
def test_empty_live_path_is_refused_before_any_delete(bad):
    with pytest.raises(ValueError):
        ins.uninstall_script(bad, MAC)
    with pytest.raises(ValueError):
        ins.install_script(bad, WIN, "x", "y")


def test_remove_dir_under_home_only_takes_the_named_dot_folder(tmp_path):
    home = str(tmp_path)
    good = tmp_path / ".ableton-mcp"
    good.mkdir()
    (good / "catalog.db").write_text("x")
    assert ins.remove_dir_under_home(str(good), home, ".ableton-mcp") is True
    assert not good.exists()
    assert ins.remove_dir_under_home(str(good), home, ".ableton-mcp") is False
    for wrong in (home, str(tmp_path / "Music"), str(tmp_path / "x" / ".ableton-mcp")):
        with pytest.raises(ValueError):
            ins.remove_dir_under_home(wrong, home, ".ableton-mcp")


def test_script_state(tmp_path, src):
    live = _live(tmp_path, MAC)
    assert ins.script_state(live, MAC, src) == "absent"
    ins.install_script(live, MAC, src, str(tmp_path / "bk"))
    assert ins.script_state(live, MAC, src) == "current"
    dest = os.path.join(ins.scripts_dir(live, MAC), "AbletonMCP", "__init__.py")
    with open(dest, "a") as f:
        f.write("# older build\n")
    assert ins.script_state(live, MAC, src) == "different"
    with open(dest, "w") as f:
        f.write(THEIRS)
    assert ins.script_state(live, MAC, src) == "not_ours"


def test_find_live_installs_windows_needs_a_scripts_folder(tmp_path):
    pd = tmp_path / "ProgramData"
    _live(pd / "Ableton", WIN, "Live 12 Suite")
    _live(pd / "Ableton", WIN, "Live 11 Suite")
    (pd / "Ableton" / "Live 10 Leftover").mkdir()
    found = ins.find_live_installs(WIN, str(tmp_path), str(pd))
    assert [os.path.basename(f) for f in found] == ["Live 11 Suite", "Live 12 Suite"]


def test_running_as_plugin():
    assert ins.running_as_plugin("/x/repo", {"CLAUDE_PLUGIN_ROOT": "/x/repo/"}) is True
    # a stale variable naming some other folder does not make this a plugin
    assert ins.running_as_plugin("/x/repo", {"CLAUDE_PLUGIN_ROOT": "/p"}) is False
    assert ins.running_as_plugin(
        r"C:\Users\me\.claude\plugins\cache\m\ableton\0.36.0", {}) is True
    assert ins.running_as_plugin("/Users/me/git/ableton-mcp-max", {}) is False


def _fake_claude(scopes=()):
    """A claude stand-in holding a set of scopes the server is registered in."""
    calls = []
    state = {"scopes": set(scopes), "fail_add": False}

    def run(cmd, **k):
        calls.append((cmd[1:], k.get("cwd")))
        a = cmd[1:]
        if a[:2] == ["mcp", "get"]:
            return types.SimpleNamespace(returncode=0 if "user" in state["scopes"] else 1,
                                         stdout="", stderr="")
        if a[:2] == ["mcp", "add"]:
            if state["fail_add"]:
                return types.SimpleNamespace(returncode=1, stdout="", stderr="boom")
            state["scopes"].add(a[a.index("--scope") + 1])
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")
        if a[:2] == ["mcp", "remove"]:
            scope = a[a.index("-s") + 1]
            had = scope in state["scopes"]
            state["scopes"].discard(scope)
            return types.SimpleNamespace(returncode=0 if had else 1, stdout="", stderr="")
        raise AssertionError(cmd)
    return calls, state, dict(which=lambda n: "/bin/claude", run=run)


def test_register_is_user_scope_idempotent_and_runs_from_home():
    calls, state, kw = _fake_claude()
    assert ins.register("/my repo", "/home/me", **kw) == "registered"
    add = [c for c in calls if c[0][:2] == ["mcp", "add"]]
    assert add == [(["mcp", "add", "--scope", "user", "AbletonMCPMax", "--", "uv", "run",
                     "--directory", "/my repo", "ableton-mcp-max"], "/home/me")]
    assert ins.register("/my repo", "/home/me", **kw) == "already"
    assert len([c for c in calls if c[0][:2] == ["mcp", "add"]]) == 1
    # every lookup ran from home, never from inside the repo
    assert {cwd for a, cwd in calls if a[:2] == ["mcp", "get"]} == {"/home/me"}


def test_register_without_claude_or_on_failure():
    none = dict(which=lambda n: None, run=None)
    assert ins.register("/r", "/h", **none) == "no_claude"
    assert ins.unregister("/r", "/h", **none) == "no_claude"
    _, state, kw = _fake_claude()
    state["fail_add"] = True
    assert ins.register("/r", "/h", **kw).startswith("failed: boom")


def test_unregister_removes_user_and_old_local_scope_never_project(tmp_path):
    root = str(tmp_path)
    calls, state, kw = _fake_claude({"user", "local", "project"})
    assert ins.unregister(root, "/h", **kw) == "removed"
    assert state["scopes"] == {"project"}
    removes = [(a[a.index("-s") + 1], cwd) for a, cwd in calls]
    assert removes == [("user", "/h"), ("local", root)]
    assert ins.unregister(root, "/h", **kw) == "absent"
    _, state, kw = _fake_claude({"local"})
    assert ins.unregister(root, "/h", **kw) == "removed"


class _CallNames(object):
    """The fake's (args, cwd) log, seen as a list of args."""
    def __init__(self, raw):
        self.raw = raw

    def args(self):
        return [a for a, _cwd in self.raw]


def _fake_codex(registered=False):
    """A codex stand-in: get / add / remove on one server entry."""
    calls = []
    state = {"on": registered}

    def run(cmd, **k):
        calls.append((cmd[1:], k.get("cwd")))
        a = cmd[1:]
        ok = types.SimpleNamespace(returncode=0, stdout="", stderr="")
        if a[:2] == ["mcp", "get"]:
            return types.SimpleNamespace(returncode=0 if state["on"] else 1,
                                         stdout="", stderr="")
        if a[:2] == ["mcp", "add"]:
            state["on"] = True
            return ok
        if a[:2] == ["mcp", "remove"]:
            state["on"] = False
            return ok              # Codex exits 0 even when nothing was there
        raise AssertionError(cmd)
    return calls, state, run


def test_codex_register_is_idempotent_and_runs_from_home():
    calls, state, run = _fake_codex()
    kw = dict(which=lambda n: "/bin/codex", run=run)
    assert ins.codex_register("/my repo", "/home/me", **kw) == "registered"
    assert ins.codex_register("/my repo", "/home/me", **kw) == "already"
    adds = [c for c in calls if c[0][:2] == ["mcp", "add"]]
    assert adds == [(["mcp", "add", "AbletonMCPMax", "--", "uv", "run", "--directory",
                      "/my repo", "ableton-mcp-max"], "/home/me")]
    assert ins.codex_is_registered("/home/me", **kw) is True


def test_codex_unregister_reports_absent_and_missing_codex():
    calls, state, run = _fake_codex(registered=True)
    kw = dict(which=lambda n: "/bin/codex", run=run)
    assert ins.codex_unregister("/h", **kw) == "removed"
    assert ins.codex_unregister("/h", **kw) == "absent"     # no second remove sent
    assert len([c for c in calls if c[0][:2] == ["mcp", "remove"]]) == 1
    none = dict(which=lambda n: None, run=None)
    assert ins.codex_unregister("/h", **none) == "no_codex"
    assert ins.codex_register("/r", "/h", **none) == "no_codex"
    assert ins.codex_is_registered("/h", **none) is None


def _cli(tmp_path, monkeypatch, argv, platform=WIN, plugin=False, codex=None):
    """Run the CLI against a temp home, temp Live, a fake claude and, when
    `codex` is a _fake_codex() run function, a fake codex."""
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    repo = tmp_path / "repo"
    monkeypatch.delenv("CLAUDE_PLUGIN_ROOT", raising=False)
    if plugin:
        monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(repo))
    calls, _state, kw = _fake_claude()
    calls = _CallNames(calls)

    def which(name):
        if name == "codex":
            return "/bin/codex" if codex else None
        return kw["which"](name)

    def run(cmd, **k):
        if cmd[0] == "/bin/codex":
            return codex(cmd, **k)
        return kw["run"](cmd, **k)
    monkeypatch.setattr(ins.shutil, "which", which)
    monkeypatch.setattr(ins.subprocess, "run", run)
    monkeypatch.setattr(ins, "port_open", lambda *a, **k: False)
    rc = ins.cli(argv, platform=platform, home=str(home), root=str(repo))
    return rc, calls, home


def test_cli_install_status_uninstall_round_trip(tmp_path, src, monkeypatch, capsys):
    live = _live(tmp_path, WIN)
    rc, calls, home = _cli(tmp_path, monkeypatch, ["install", "--live", live])
    out = capsys.readouterr().out
    assert rc == 0 and "installed" in out and "registered" in out
    assert "Restart Ableton Live" in out
    assert [a[:2] for a in calls.args() if a[1] == "add"] == [["mcp", "add"]]
    assert {cwd for _a, cwd in calls.raw} == {str(home)}

    (home / ".ableton-mcp").mkdir()
    (home / ".ableton-mcp-rs-backups").mkdir()
    rc, _, _ = _cli(tmp_path, monkeypatch, ["status", "--live", live])
    out = capsys.readouterr().out
    assert rc == 0 and "matches this version" in out and "not answering" in out

    rc, _, _ = _cli(tmp_path, monkeypatch, ["uninstall", "--live", live])
    out = capsys.readouterr().out
    assert rc == 0 and "removed" in out
    assert not (home / ".ableton-mcp").exists()
    assert (home / ".ableton-mcp-rs-backups").exists()      # kept without --purge
    assert os.listdir(ins.scripts_dir(live, WIN)) == []

    rc, _, _ = _cli(tmp_path, monkeypatch, ["uninstall", "--live", live, "--purge"])
    capsys.readouterr()
    assert rc == 0 and not (home / ".ableton-mcp-rs-backups").exists()


def test_cli_registers_with_codex_too_and_removes_it(tmp_path, src, monkeypatch, capsys):
    live = _live(tmp_path, MAC)
    ccalls, cstate, crun = _fake_codex()
    rc, _, _ = _cli(tmp_path, monkeypatch, ["install", "--live", live], platform=MAC, codex=crun)
    out = capsys.readouterr().out
    assert rc == 0 and cstate["on"] is True
    assert out.split("Codex\n", 1)[1].startswith("  registered")
    rc, _, _ = _cli(tmp_path, monkeypatch, ["status", "--live", live], platform=MAC, codex=crun)
    assert "Codex\n  registered as AbletonMCPMax" in capsys.readouterr().out
    rc, _, _ = _cli(tmp_path, monkeypatch, ["uninstall", "--live", live], platform=MAC, codex=crun)
    out = capsys.readouterr().out
    assert rc == 0 and cstate["on"] is False and "Codex\n  removed" in out


def test_cli_without_codex_says_so_and_no_register_skips_it(tmp_path, src, monkeypatch, capsys):
    live = _live(tmp_path, MAC)
    rc, _, _ = _cli(tmp_path, monkeypatch, ["install", "--live", live], platform=MAC)
    assert rc == 0 and "codex command is not on PATH" in capsys.readouterr().out
    ccalls, cstate, crun = _fake_codex()
    rc, _, _ = _cli(tmp_path, monkeypatch, ["install", "--live", live, "--no-register"],
                    platform=MAC, codex=crun)
    capsys.readouterr()
    assert rc == 0 and ccalls == [] and cstate["on"] is False


def test_cli_plugin_copy_does_not_register_codex(tmp_path, src, monkeypatch, capsys):
    live = _live(tmp_path, MAC)
    ccalls, cstate, crun = _fake_codex()
    rc, _, _ = _cli(tmp_path, monkeypatch, ["install", "--live", live], platform=MAC,
                    plugin=True, codex=crun)
    out = capsys.readouterr().out
    assert rc == 0 and cstate["on"] is False and "register Codex from a clone" in out


def test_cli_install_as_plugin_never_registers(tmp_path, src, monkeypatch, capsys):
    live = _live(tmp_path, MAC)
    rc, calls, _ = _cli(tmp_path, monkeypatch, ["install", "--live", live],
                        platform=MAC, plugin=True)
    out = capsys.readouterr().out
    assert rc == 0 and calls.raw == [] and "plugin registers the server itself" in out


def test_cli_install_with_no_live_fails_cleanly(tmp_path, src, monkeypatch, capsys):
    monkeypatch.setenv("ProgramData", str(tmp_path / "empty"))
    rc, calls, _ = _cli(tmp_path, monkeypatch, ["install"])
    assert rc == 1 and "no Ableton Live" in capsys.readouterr().out and calls.raw == []


def test_entry_point_without_a_command_starts_the_server(monkeypatch):
    """`ableton-mcp-max` with no arguments is what Claude Code launches: it
    must reach the server, and must not import or run the installer CLI."""
    from ableton_mcp_max import cli, server
    started = []
    monkeypatch.setattr(server, "main", lambda: started.append(True))
    monkeypatch.setattr(ins, "cli", lambda argv: pytest.fail("installer ran"))
    monkeypatch.setattr("sys.argv", ["ableton-mcp-max"])
    cli.main()
    assert started == [True]


def test_entry_point_routes_commands_to_the_installer(monkeypatch):
    from ableton_mcp_max import cli
    seen = []
    monkeypatch.setattr(ins, "cli", lambda argv: seen.append(argv) or 0)
    monkeypatch.setattr("sys.argv", ["ableton-mcp-max", "status", "--live", "X"])
    with pytest.raises(SystemExit) as e:
        cli.main()
    assert e.value.code == 0 and seen == [["status", "--live", "X"]]


def test_installer_does_not_import_the_server():
    import subprocess
    import sys
    code = ("import sys; import ableton_mcp_max.installer; "
            "sys.exit(1 if 'ableton_mcp_max.server' in sys.modules else 0)")
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0

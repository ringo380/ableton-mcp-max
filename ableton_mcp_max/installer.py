"""Install, uninstall and status for the two halves outside this package: the
Remote Script inside each Ableton Live, and the MCP server registration in
Claude Code and in Codex (each only when its command is installed).

Pure stdlib and free of any server import, so `ableton-mcp-max install` runs
without starting the server. Every function takes its paths as arguments; only
`cli()` reads the real machine.
"""
from __future__ import annotations

import argparse
import filecmp
import glob
import os
import shutil
import socket
import subprocess
import sys
import time

SCRIPT_NAME = "AbletonMCP"
SERVER_NAME = "AbletonMCPMax"
LIVE_PORT = 9877
# Strings found in this project's Remote Script and not in the upstream
# project's, which installs under the same folder name.
OURS_MARKERS = ("LISTENER_BUFFER_MAX", "get_application_version")


def repo_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def remote_script_source(root=None):
    """Path of the Remote Script shipped with this copy, or None."""
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (
        os.path.join(root or repo_root(), "remote_script", SCRIPT_NAME, "__init__.py"),
        os.path.join(here, "_data", "remote_script.py"),      # wheel install
    ):
        if os.path.isfile(cand):
            return cand
    return None


def scripts_dir(live_root, platform):
    """The 'MIDI Remote Scripts' folder of one Live install."""
    if platform == "win32":
        return os.path.join(live_root, "Resources", "MIDI Remote Scripts")
    return os.path.join(live_root, "Contents", "App-Resources", "MIDI Remote Scripts")


def find_live_installs(platform, home, program_data=None):
    """Every Live install that has a MIDI Remote Scripts folder."""
    if platform == "win32":
        base = os.path.join(program_data or r"C:\ProgramData", "Ableton")
        cands = glob.glob(os.path.join(base, "Live*"))
    else:
        cands = (glob.glob("/Applications/Ableton*Live*.app")
                 + glob.glob(os.path.join(home, "Applications", "Ableton*Live*.app")))
    return sorted(c for c in cands if os.path.isdir(scripts_dir(c, platform)))


def is_ours(script_folder):
    """True when the installed AbletonMCP folder is this project's script."""
    try:
        with open(os.path.join(script_folder, "__init__.py"), encoding="utf-8",
                  errors="replace") as f:
            text = f.read()
    except OSError:
        return False
    return any(m in text for m in OURS_MARKERS)


def _checked_target(live_root, platform):
    """The AbletonMCP folder for one Live. Raises unless the path has exactly
    the expected shape, so a delete can never land anywhere else."""
    if not live_root or not str(live_root).strip():
        raise ValueError("empty Live path")
    target = os.path.join(scripts_dir(live_root, platform), SCRIPT_NAME)
    parts = os.path.normpath(target).split(os.sep)
    if parts[-2:] != ["MIDI Remote Scripts", SCRIPT_NAME]:
        raise ValueError("refusing to touch unexpected path: %s" % target)
    return target


def _sudo_copy(src, target):
    """macOS fallback when the app bundle is not writable by the user."""
    user = subprocess.check_output(["/usr/bin/id", "-un"], text=True).strip()
    subprocess.check_call(["sudo", "/bin/mkdir", "-p", target])
    subprocess.check_call(["sudo", "/bin/cp", src, os.path.join(target, "__init__.py")])
    subprocess.call(["sudo", "/bin/rm", "-rf", os.path.join(target, "__pycache__")])
    # Live silently skips a root-owned script folder.
    subprocess.check_call(["sudo", "/usr/sbin/chown", "-R", user, target])


def install_script(live_root, platform, src, backup_dir, sudo_copy=_sudo_copy):
    """Copy the Remote Script into one Live. Returns a status dict.
    action: 'installed' | 'updated' | 'unchanged'."""
    target = _checked_target(live_root, platform)
    dest = os.path.join(target, "__init__.py")
    out = {"live": live_root, "target": target}
    if os.path.isfile(dest) and filecmp.cmp(src, dest, shallow=False):
        out["action"] = "unchanged"
        return out
    existed = os.path.isdir(target)
    if existed:
        # Backups stay OUTSIDE the Remote Scripts folder: Live imports every
        # subfolder there as a control surface.
        os.makedirs(backup_dir, exist_ok=True)
        label = os.path.basename(live_root.rstrip("/\\")).replace(".app", "")
        bk = os.path.join(backup_dir, "%s.%s.bak.%s" % (
            SCRIPT_NAME, label, time.strftime("%Y%m%d-%H%M%S")))
        shutil.copytree(target, bk, ignore=shutil.ignore_patterns("__pycache__"))
        out["backup"] = bk
    try:
        os.makedirs(target, exist_ok=True)
        shutil.copyfile(src, dest)
        shutil.rmtree(os.path.join(target, "__pycache__"), ignore_errors=True)
    except PermissionError:
        if platform == "win32":
            raise
        sudo_copy(src, target)
        out["used_sudo"] = True
    if not (os.path.isfile(dest) and filecmp.cmp(src, dest, shallow=False)):
        raise OSError("copy did not land: %s still differs from the source" % dest)
    out["action"] = "updated" if existed else "installed"
    return out


def uninstall_script(live_root, platform, force=False):
    """Remove the Remote Script from one Live. Returns a status dict.
    action: 'removed' | 'absent' | 'skipped_not_ours'."""
    target = _checked_target(live_root, platform)
    out = {"live": live_root, "target": target}
    if not os.path.isdir(target):
        out["action"] = "absent"
        return out
    if not force and not is_ours(target):
        out["action"] = "skipped_not_ours"
        return out
    try:
        shutil.rmtree(target)
    except PermissionError:
        if platform == "win32":
            raise
        subprocess.check_call(["sudo", "/bin/rm", "-rf", target])
    if os.path.exists(target):
        raise OSError("could not remove %s" % target)
    out["action"] = "removed"
    return out


def script_state(live_root, platform, src):
    """'current' | 'different' | 'not_ours' | 'absent' for one Live."""
    target = _checked_target(live_root, platform)
    dest = os.path.join(target, "__init__.py")
    if not os.path.isfile(dest):
        return "absent"
    if src and filecmp.cmp(src, dest, shallow=False):
        return "current"
    return "different" if is_ours(target) else "not_ours"


def remove_dir_under_home(path, home, expected_name):
    """Delete one of our own dot-folders. True if something was removed."""
    path = os.path.normpath(path)
    if os.path.basename(path) != expected_name or os.path.dirname(path) != os.path.normpath(home):
        raise ValueError("refusing to remove unexpected path: %s" % path)
    if not os.path.isdir(path):
        return False
    shutil.rmtree(path)
    return True


def running_as_plugin(root, environ):
    """True when this copy is a Claude Code plugin, which registers its own
    server; a second registration would start two."""
    def norm(p):
        return os.path.normcase(os.path.normpath(p)).replace("\\", "/").rstrip("/")
    # The variable alone proves nothing: it can be left over from another
    # plugin or another machine. It counts only when it names this copy.
    env = environ.get("CLAUDE_PLUGIN_ROOT")
    if env and norm(env) == norm(root):
        return True
    return "/.claude/plugins/" in norm(root) + "/"


def port_open(port=LIVE_PORT, timeout=1.5):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout):
            return True
    except OSError:
        return False


# ---- Claude Code registration -------------------------------------------------

def _claude(args, cwd, which=None, run=None):
    """Run the claude command from `cwd`. Always the home folder, never this
    repo: inside the repo the lookup matches the plugin's own .mcp.json (a
    project-scope entry that only works inside the plugin runtime), which
    would read as 'already registered' and could be edited by a remove."""
    exe = (which or shutil.which)("claude")
    if not exe:
        return None
    return (run or subprocess.run)([exe] + args, capture_output=True, text=True, cwd=cwd)


def is_registered(home, **kw):
    r = _claude(["mcp", "get", SERVER_NAME], home, **kw)
    return None if r is None else r.returncode == 0


def register(root, home, **kw):
    """Register at user scope, so the server is there whichever folder Claude
    Code is started in. 'registered' | 'already' | 'no_claude' | 'failed: ...'"""
    state = is_registered(home, **kw)
    if state is None:
        return "no_claude"
    if state:
        return "already"
    r = _claude(["mcp", "add", "--scope", "user", SERVER_NAME, "--", "uv", "run",
                 "--directory", root, "ableton-mcp-max"], home, **kw)
    if r.returncode != 0:
        return "failed: %s" % (r.stderr or r.stdout).strip()[:200]
    return "registered"


def unregister(root, home, **kw):
    """Remove the user-scope entry, and a local-scope one an older setup
    script may have left for this folder. Project scope (.mcp.json) is never
    touched. 'removed' | 'absent' | 'no_claude'"""
    user = _claude(["mcp", "remove", SERVER_NAME, "-s", "user"], home, **kw)
    if user is None:
        return "no_claude"
    local = _claude(["mcp", "remove", SERVER_NAME, "-s", "local"],
                    root if os.path.isdir(root) else home, **kw)
    return "removed" if 0 in (user.returncode, local.returncode) else "absent"


# ---- Codex registration ---------------------------------------------------------

def _codex(args, cwd, which=None, run=None):
    exe = (which or shutil.which)("codex")
    if not exe:
        return None
    return (run or subprocess.run)([exe] + args, capture_output=True, text=True, cwd=cwd)


def codex_is_registered(home, **kw):
    r = _codex(["mcp", "get", SERVER_NAME], home, **kw)
    return None if r is None else r.returncode == 0


def codex_register(root, home, **kw):
    """Add the server to Codex's global config (~/.codex/config.toml).
    'registered' | 'already' | 'no_codex' | 'failed: ...'"""
    state = codex_is_registered(home, **kw)
    if state is None:
        return "no_codex"
    if state:
        return "already"
    r = _codex(["mcp", "add", SERVER_NAME, "--", "uv", "run", "--directory", root,
                "ableton-mcp-max"], home, **kw)
    if r.returncode != 0:
        return "failed: %s" % (r.stderr or r.stdout).strip()[:200]
    return "registered"


def codex_unregister(home, **kw):
    """'removed' | 'absent' | 'no_codex'. Codex's remove succeeds even when
    there is nothing to remove, so ask first."""
    state = codex_is_registered(home, **kw)
    if state is None:
        return "no_codex"
    if not state:
        return "absent"
    _codex(["mcp", "remove", SERVER_NAME], home, **kw)
    return "removed" if codex_is_registered(home, **kw) is False else "failed: still listed"


# ---- command line ---------------------------------------------------------------

COMMANDS = ("install", "uninstall", "status")


def _lives(args, platform, home):
    if args.live:
        return [args.live]
    return find_live_installs(platform, home, os.environ.get("ProgramData"))


def _cmd_install(args, platform, home, root):
    src = remote_script_source(root)
    if not src:
        print("ERROR: the Remote Script source is missing from this copy.")
        return 1
    lives = _lives(args, platform, home)
    if not lives:
        print("ERROR: no Ableton Live 11 or 12 install found. Pass --live <path>.")
        return 1
    backup_dir = os.path.join(home, ".ableton-mcp-rs-backups")
    rc = 0
    print("Remote Script")
    for live in lives:
        try:
            r = install_script(live, platform, src, backup_dir)
        except (OSError, ValueError, subprocess.CalledProcessError) as e:
            rc = 1
            print("  FAILED  %s\n          %s" % (live, e))
            if platform == "win32" and isinstance(e, PermissionError):
                print("          Run this again from an Administrator terminal.")
            continue
        print("  %-9s %s" % (r["action"], r["target"]))
        if r.get("backup"):
            print("            previous copy kept at %s" % r["backup"])
    print("Claude Code")
    if args.no_register or running_as_plugin(root, os.environ):
        print("  skipped   the plugin registers the server itself"
              if not args.no_register else "  skipped   --no-register")
    else:
        state = register(root, home)
        if state == "no_claude":
            print("  skipped   the claude command is not on PATH. Register later with:")
            print("            claude mcp add --scope user %s -- uv run --directory \"%s\" "
                  "ableton-mcp-max" % (SERVER_NAME, root))
        else:
            print("  %s" % state)
            if state.startswith("failed"):
                rc = 1
    print("Codex")
    if args.no_register:
        print("  skipped   --no-register")
    elif running_as_plugin(root, os.environ):
        print("  skipped   a plugin copy moves on every update; register Codex from a clone")
    else:
        state = codex_register(root, home)
        if state == "no_codex":
            print("  skipped   the codex command is not on PATH")
        else:
            print("  %s" % state)
            if state.startswith("failed"):
                rc = 1
    print("")
    print("Next:")
    print("  1. Restart Ableton Live.")
    print("  2. In Live's Settings, Link, Tempo & MIDI tab, set a Control Surface")
    print("     to AbletonMCP. Leave Input and Output as None.")
    print("  3. Restart Claude Code or Codex.")
    return rc


def _cmd_uninstall(args, platform, home, root):
    rc = 0
    print("Remote Script")
    lives = _lives(args, platform, home)
    if not lives:
        print("  none      no Ableton Live install found")
    for live in lives:
        try:
            r = uninstall_script(live, platform, force=args.force)
        except (OSError, ValueError, subprocess.CalledProcessError) as e:
            rc = 1
            print("  FAILED  %s\n          %s" % (live, e))
            continue
        if r["action"] == "skipped_not_ours":
            print("  kept      %s" % r["target"])
            print("            it is a different project's script; --force removes it")
        else:
            print("  %-9s %s" % (r["action"], r["target"]))
    print("Claude Code")
    if args.no_register:
        print("  skipped   --no-register")
    elif running_as_plugin(root, os.environ):
        print("  skipped   installed as a plugin: remove it with /plugin uninstall")
    else:
        state = unregister(root, home)
        print("  %s" % ("skipped   the claude command is not on PATH"
                        if state == "no_claude" else state))
    print("Codex")
    if args.no_register:
        print("  skipped   --no-register")
    else:
        state = codex_unregister(home)
        print("  %s" % ("skipped   the codex command is not on PATH"
                        if state == "no_codex" else state))
        if state.startswith("failed"):
            rc = 1
    print("Local data")
    removed = remove_dir_under_home(os.path.join(home, ".ableton-mcp"), home, ".ableton-mcp")
    print("  %-9s %s (catalog cache)" % ("removed" if removed else "absent",
                                         os.path.join(home, ".ableton-mcp")))
    backups = os.path.join(home, ".ableton-mcp-rs-backups")
    if args.purge:
        removed = remove_dir_under_home(backups, home, ".ableton-mcp-rs-backups")
        print("  %-9s %s (script backups)" % ("removed" if removed else "absent", backups))
    elif os.path.isdir(backups):
        print("  kept      %s (script backups; --purge removes them)" % backups)
    print("")
    print("Not touched: your Live sets, rendered audio, presets and stems, and any")
    print("MCP Tap device you added to your User Library.")
    print("Restart Ableton Live to unload the control surface.")
    if not running_as_plugin(root, os.environ):
        print("This folder can now be deleted: %s" % root)
    return rc


def _cmd_status(args, platform, home, root):
    src = remote_script_source(root)
    words = {"current": "installed, matches this version",
             "different": "installed, a different version",
             "not_ours": "a different project's AbletonMCP script",
             "absent": "not installed"}
    print("Remote Script")
    lives = _lives(args, platform, home)
    if not lives:
        print("  no Ableton Live install found")
    for live in lives:
        print("  %s\n    %s" % (live, words[script_state(live, platform, src)]))
    print("Live connection (port %d)" % LIVE_PORT)
    print("  %s" % ("answering" if port_open() else
                    "not answering - is Live running with the AbletonMCP control surface?"))
    print("Claude Code")
    if running_as_plugin(root, os.environ):
        print("  installed as a plugin")
    else:
        state = is_registered(home)
        print("  %s" % {None: "the claude command is not on PATH",
                        True: "registered as %s" % SERVER_NAME,
                        False: "not registered"}[state])
    print("Codex")
    state = codex_is_registered(home)
    print("  %s" % {None: "the codex command is not on PATH",
                    True: "registered as %s" % SERVER_NAME,
                    False: "not registered"}[state])
    return 0


def cli(argv, platform=None, home=None, root=None):
    p = argparse.ArgumentParser(
        prog="ableton-mcp-max",
        description="With no command, runs the MCP server. The commands below set "
                    "up or remove the Live Remote Script and the Claude Code and Codex "
                    "registrations.")
    sub = p.add_subparsers(dest="command", required=True)
    for name, text in (("install", "install the Remote Script and register the server"),
                       ("uninstall", "remove the Remote Script, registration and cache"),
                       ("status", "show what is installed")):
        s = sub.add_parser(name, help=text, description=text)
        s.add_argument("--live", help="one Live install to target, instead of all found "
                       "(the .app on macOS, C:\\ProgramData\\Ableton\\Live ... on Windows)")
        if name != "status":
            s.add_argument("--no-register", action="store_true",
                           help="leave the Claude Code and Codex registrations as they are")
        if name == "uninstall":
            s.add_argument("--force", action="store_true",
                           help="remove an AbletonMCP script even if it is another project's")
            s.add_argument("--purge", action="store_true",
                           help="also delete the Remote Script backups")
    args = p.parse_args(argv)
    platform = platform or sys.platform
    home = home or os.path.expanduser("~")
    root = root or repo_root()
    return {"install": _cmd_install, "uninstall": _cmd_uninstall,
            "status": _cmd_status}[args.command](args, platform, home, root)

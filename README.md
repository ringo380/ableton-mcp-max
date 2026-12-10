# ableton-mcp-max

Drive Ableton Live 11 and 12 from Claude Code or Codex, on macOS and Windows. An MCP
server plus a Live Remote Script expose 195 tools: tracks, clips, MIDI notes,
devices and racks, mixer and routing, automation, arrangement, scenes,
transport, audio export, metering, set analysis, stem import, Serum 2 patch
editing, Ozone mastering, and preset generation.

Forked from [ahujasid/ableton-mcp](https://github.com/ahujasid/ableton-mcp)
and extended toward broad Live Object Model coverage.

**Documentation:** [ringo380.github.io/ableton-mcp-max](https://ringo380.github.io/ableton-mcp-max/) - landing page, install guide, and reference for all 195 tools.

## Install
Runs on macOS and Windows (Live 11 or 12). Needs [uv](https://docs.astral.sh/uv/).

### As a Claude Code plugin (recommended)

In Claude Code:

```
/plugin marketplace add robworks-code/robworks-claude-code-plugins
/plugin install ableton@robworks-claude-code-plugins
/ableton:setup
```

`/ableton:setup` installs the Remote Script into Live and walks you through
enabling the control surface. To remove everything later, run
`/ableton:uninstall`, then `/plugin uninstall ableton@robworks-claude-code-plugins`.

### From a clone

1. From this folder, run:

   ```
   uv run ableton-mcp-max install
   ```

   It copies the Remote Script into every Ableton Live it finds and registers the
   MCP server with Claude Code and with Codex, whichever of the two is
   installed. Running it again changes nothing.
2. Restart Ableton Live; enable **AbletonMCP** under Settings → Link, Tempo & MIDI → Control Surface (Settings is under the Live menu on macOS, the Options menu on Windows).
3. Restart Claude Code or Codex.

`uv run ableton-mcp-max status` shows what is installed and whether Live is answering.

The tools that drive Live's own windows (`save_set`, `save_set_as`, `render_audio`,
`restart_live`, `set_arrangement_automation`, and the Serum and Ozone edits that
reload the set) use System Events on macOS and Live's native menu, UI Automation and
the stock Save dialog on Windows. On macOS the app that runs Claude Code or Codex
(for example, Terminal) needs Accessibility permission, under System Settings →
Privacy & Security → Accessibility. The permission belongs to that app, not to Live.
The Mac must be unlocked, and Live comes to the front for a few seconds. On Windows
they briefly bring Live's Save dialog to the front to type a file name.

### With Codex

The server is a standard MCP server over stdio, so Codex runs it the same way
Claude Code does. Install from a clone as above: `install` adds it to Codex
with `codex mcp add AbletonMCPMax -- uv run --directory <this folder> ableton-mcp-max`.
To add it by hand instead, run that command yourself.

- All 195 tools work the same. The `/ableton:` commands and the bundled skills
  are Claude Code features and are not available in Codex.
- Codex asks before each tool call. To allow this server's tools without asking,
  add `default_tools_approval_mode = "approve"` under `[mcp_servers.AbletonMCPMax]`
  in `~/.codex/config.toml`.
- Checked on macOS with Codex 0.146: install, a save, a Serum 2 edit with its
  reload, a patch read, and uninstall.

## Uninstall

```
uv run ableton-mcp-max uninstall
```

This removes the Remote Script from every Live, the Claude Code and Codex
registrations, and the catalog cache in `~/.ableton-mcp`. It does not touch your Live sets, rendered
audio, presets or stems. Restart Live afterwards, then delete this folder. If the
`AbletonMCP` control surface in Live belongs to a different project, it is left in
place unless you pass `--force`. Backups of earlier Remote Scripts stay in
`~/.ableton-mcp-rs-backups` unless you pass `--purge`.

**Optional - per-track + master metering:** drag `m4l/MCP Tap.amxd` into Live's
browser (onto User Library) once - a plain file-copy isn't indexed by the browser
- then `deploy_taps` (or drag it) onto tracks - and the Master - to unlock
loudness/true-peak/spectrum/stereo metering (Live Suite / Max for Live). See
`m4l/README.md`. The taps stream into a registry that feeds `read_track_meter`/
`measure_loudness`/`measure_mix`, the `analyze_set` mastering rules, and the
signal-backed cross-track mixing rules via `analyze_set(measure=True)`. (Replaces
the v0.7.0 master-only `MCP Audio Tap`.)

## Commands

- `/ableton:setup` - guided first-run setup: install the Remote Script, enable the Control Surface, verify the connection.
- `/ableton:uninstall` - remove the Remote Script and the catalog cache before removing the plugin.
- `/ableton:restart` - quit and relaunch Live cleanly, asking before any unsaved work is discarded.
- `/ableton:init-project` - scaffold a music project folder: brief, decisions log, sample inventory, plans.
- `/ableton:produce` - produce a full track stage by stage, pausing at each stage for you to listen.
- `/ableton:new-track` - best-practice workflow for establishing a new track via the MCP.
- `/ableton:add-to-track` - guided sequence for adding devices or clips to an existing track.
- `/ableton:analyze` - check the open set against best-practice rulesets and report findings by domain.
- `/ableton:stems` - separate an audio file into stems and lay each onto its own Arrangement track.
- `/ableton:best-practices` - cross-cutting tool-usage etiquette (restart protocol, write-lag, MIDI extended API, connection triage).
- `/ableton:tool-index` - the full tool list, grouped by area.

The plugin also ships skills for mixing, mastering, sound design, arrangement,
MIDI composition, sample use and set analysis.

## Tested with

- macOS: Live 12.4.16 Suite, Serum 2.1.5 and 2.1.4, Claude Code and Codex.
- Windows 11: Live 12.4.6 Suite, Ozone 12.
- Built on Live 11; the Remote Script stays compatible with Live 11's Python.
- Not yet tested: Ozone 11, and Ozone control on macOS at the current build.

See `PROGRESS.md` for capability status.

## Stem separation prerequisites

The `separate_stems_to_arrangement` tool (and the `/ableton:stems` command) shell
out to external command-line tools that are NOT bundled with the MCP server:

- Demucs (source separation), on your PATH:
  - macOS (Homebrew Python): `pip3 install --break-system-packages demucs`
  - Windows: `pip install demucs`
- librosa (tempo + key detection):
  - macOS: `pip3 install --break-system-packages librosa`. The analysis step
    runs under `/opt/homebrew/bin/python3`, so librosa must be installed there
    (not `/usr/bin/python3`).
  - Windows: `py -3 -m pip install librosa`. The analysis step runs under the
    `py -3` launcher.
  - To use a different interpreter on either platform, set
    `ABLETON_MCP_ANALYSIS_PYTHON` to its full path.

If `demucs` is missing, the tool returns a clear error. If librosa is missing,
stem layout still runs but tempo / key detection is skipped.

Separated stems are written under the Live User Library
(`Samples/Stems/<model>/<name>/`) so Live's browser can index and load them, and
they persist there - the Arrangement clips reference those files on disk. To keep
a set fully self-contained, use Live's Collect All and Save afterward.

## License

Free for noncommercial use under the
[PolyForm Noncommercial License 1.0.0](LICENSE) - personal study, hobby
projects, private entertainment, research, and use by nonprofits and
educational institutions.

**Commercial use requires a paid license.** That includes producing music you
sell or license, client or contract work, use inside a business, and bundling
this software into a commercial product or service. Commercial licenses are
offered by Robworks Software LLC - to arrange one, email licensing@robworks.info.

Releases up to and including v0.33.0 were published under the MIT License and
remain available under those terms. This project is a fork of
[ahujasid/ableton-mcp](https://github.com/ahujasid/ableton-mcp); see
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

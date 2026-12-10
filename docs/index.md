---
layout: default
title: Home
nav_order: 1
description: "Control Ableton Live 11 and 12 from Claude Code or Codex on macOS and Windows with 195 MCP tools."
permalink: /
---

<div class="hero" markdown="0">
  <div class="hero__eyebrow">Claude Code plugin · MCP server</div>
  <h1 class="hero__title">ableton-mcp-max</h1>
  <p class="hero__tagline">Drive Ableton Live 11 and 12 straight from Claude Code, on macOS and Windows. 195 tools spanning tracks,
  clips, MIDI, devices, mixing, automation, arrangement, scenes, transport, composition, audio export,
  set analysis, Serum 2 and Ozone control, and full preset generation - built on the Live Object Model
  with preset-XML backdoors for the controls Live keeps hidden.</p>
  <div class="stats">
    <div><div class="stats__num">195</div><div class="stats__label">Tools</div></div>
    <div><div class="stats__num">24</div><div class="stats__label">Categories</div></div>
    <div><div class="stats__num">Live 11 &amp; 12</div><div class="stats__label">Target</div></div>
    <div><div class="stats__num">Free non-commercial</div><div class="stats__label">License</div></div>
  </div>
</div>

[Browse all 195 tools](./tools/){: .btn .btn-primary .mr-2 }
[Get it on the marketplace](https://github.com/robworks-code/robworks-claude-code-plugins){: .btn }

---

## Install

The fastest path is the **Robworks marketplace** as a Claude Code plugin.

### 1. Add the marketplace and install the plugin

In Claude Code:

```
/plugin marketplace add robworks-code/robworks-claude-code-plugins
/plugin install ableton@robworks-claude-code-plugins
```

The plugin bundles the MCP server and registers it automatically over stdio (it talks to
Live on `localhost:9877`). You still need to put the **Remote Script** half inside Live -
the next step does that for you.

### 2. Run guided setup

```
/ableton:setup
```

This installs the Live Remote Script, warms the server, and walks you through enabling the
Control Surface. It expects [`uv`](https://docs.astral.sh/uv/) installed and Ableton Live 11 or 12,
on macOS or Windows.

### 3. Enable the Control Surface in Live

In Ableton: **Settings → Link, Tempo & MIDI → Control Surface → AbletonMCP** (Settings is
under the Live menu on macOS, the Options menu on Windows). Restart Live
if it was already open (Live only scans Remote Scripts at launch). Live is now listening on
`localhost:9877`.

### 4. Verify

Ask Claude to call `get_session_info`. A JSON blob with track / scene / tempo info means
both halves are connected. The first call right after enabling the surface can fail while
the server reconnects - just retry once.

> **Manual install (without the plugin):** clone
> [the repo](https://github.com/ringo380/ableton-mcp-max), run
> `uv run ableton-mcp-max install` in it, enable the Control Surface, then restart
> Claude Code.

### Using Codex

The server is a standard MCP server over stdio, so Codex can run it too. Install from a
clone as above: `uv run ableton-mcp-max install` also registers it with Codex when the
`codex` command is installed (it runs `codex mcp add AbletonMCPMax -- uv run --directory
<clone> ableton-mcp-max`). Restart Codex afterwards.

- All tools work the same. The `/ableton:` commands and the bundled skills are Claude
  Code features.
- Codex asks before each tool call. To allow this server's tools without asking, add
  `default_tools_approval_mode = "approve"` under `[mcp_servers.AbletonMCPMax]` in
  `~/.codex/config.toml`.

### macOS permission

Saving, exporting audio, restarting Live, arrangement automation, and the Serum and
Ozone edits that reload the set work Live's own menus, because Live has no scripting
command for them. On macOS the app that runs Claude Code or Codex (for example,
Terminal) needs Accessibility permission for that, under **System Settings →
Privacy & Security → Accessibility**. The permission belongs to that app, not to
Live. The Mac must be unlocked, and Live comes to the front for a few seconds.

### Uninstall

Run `/ableton:uninstall` (or `uv run ableton-mcp-max uninstall` in a manual install).
It removes the Remote Script from every Live, the Claude Code and Codex registrations,
and the catalog cache. Your Live sets, rendered audio, presets and stems are not touched.
Restart Live afterwards, then remove the plugin with
`/plugin uninstall ableton@robworks-claude-code-plugins`.

---

## What you can do

- **Tracks & session** - create / duplicate / delete tracks, fold groups, drive selection and the detail view, undo/redo.
- **Clips & MIDI** - create clips, edit notes with the Live 11 extended note API, loop, quantize, launch, and stop.
- **Devices & racks** - read and set device parameters, rack macros, and chains; load instruments and effects.
- **Mixer & routing** - volume, pan, sends, and input/output routing for every track type.
- **Automation** - read and write clip automation envelopes for any automatable parameter.
- **Arrangement** - cue points, the arrangement loop, and timeline clips.
- **Transport** - tempo, groove, metronome, recording, punch, and the playhead.
- **Presets** - generate Wavetable and Simpler presets and patch racks (macros, zones, mappings) through the preset-XML backdoor - reaching controls the LOM doesn't expose.
- **Composition** - generate chord progressions, basslines, melodies and drum patterns, then humanize, swing, harmonize or arpeggiate them.
- **Save & export** - save the set and render audio through Live's own Export dialog, with guards that keep a render from changing the set.
- **Metering & analysis** - loudness, true peak and spectrum per track and on the master, and a best-practice report on the open set with fixes it can apply.
- **Stems & samples** - separate audio into stems, place stem packs on the timeline, search samples, and fill drum racks.
- **Serum 2 & Ozone** - edit Serum 2 oscillators, filters, envelopes, LFOs, macros, FX and mod routes, and set up an Ozone mastering chain.
- **Catalog & recommendations** - a local index of your presets, plugins and samples, with instrument picks based on a MIDI part's own notes.

[See the full tool reference →](./tools/){: .btn .btn-primary }

---

## How it works

Two halves talk over `localhost:9877`:

- A **FastMCP server** (Python, launched by Claude Code) exposes the 195 `@mcp.tool()` functions.
- A **Remote Script** running inside Live's own Python applies them against the Live Object Model.

Values are resolved, normalized, and clamped on the server, so the Remote Script just applies
already-canonical commands. Controls that the LOM marks read-only or doesn't expose at all
(sample refs, wavetables, macro mappings) are reached by patching factory preset `.adv`/`.adg`
XML and loading the result through the browser.

---

_Not affiliated with or endorsed by Ableton AG. "Ableton" and "Live" are trademarks of Ableton AG._

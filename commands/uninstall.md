---
description: Remove what the ableton plugin installed outside itself - the Live Remote Script and the catalog cache - before removing the plugin.
disable-model-invocation: true
allowed-tools: ["Bash", "Read"]
---

# /ableton:uninstall

Removing the plugin does not remove the Remote Script it put inside Ableton Live. This command does that part. It works the same on macOS and Windows.

## 1. Show what is installed

```bash
uv run --directory "$CLAUDE_PLUGIN_ROOT" ableton-mcp-max status
```

Tell the user what it found before removing anything.

## 2. Remove it

```bash
uv run --directory "$CLAUDE_PLUGIN_ROOT" ableton-mcp-max uninstall --no-register
```

`--no-register` because the plugin owns the server registration; removing the plugin in step 4 removes it.

This removes:

- the `AbletonMCP` Remote Script from every Ableton Live found
- the catalog cache in `~/.ableton-mcp`

It does NOT touch the user's Live sets, rendered audio, presets, stems, or an MCP Tap device they added to their User Library. Say so.

Read the output and relay it:

- `kept ... a different project's script` - the `AbletonMCP` folder in that Live belongs to another project (the upstream ableton-mcp uses the same name). Leave it unless the user asks; `--force` removes it.
- `kept ... script backups` - earlier Remote Scripts saved by the installer stay in `~/.ableton-mcp-rs-backups`. Offer `--purge` only if the user wants them gone.
- `FAILED` on Windows with a permission error - it must be run from an Administrator terminal.

## 3. Restart Live

Live keeps the control surface loaded until it restarts. Ask the user to quit and reopen Live (or to do it later). The Control Surface slot that pointed at AbletonMCP resets to None by itself.

## 4. Remove the plugin (user does this)

Tell the user to run:

```
/plugin uninstall ableton@robworks-claude-code-plugins
```

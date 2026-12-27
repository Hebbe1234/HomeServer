# MCP resources

Spike result for #1700 (part of #1565): the hub exposes read-only MCP resources next to its tools.

## Registering

The pinned SDK (`mcp>=2.3,<3`) has `MCPServer.resource(uri, *, name, title, description,
mime_type, ...)`, a decorator used inside `build_mcp` (`src/homeserver/mcp/server.py`) exactly
like `@mcp.tool`. A URI without `{params}` is a fixed resource; with params it is a template. The
function may be async and returns `str` (text content), `bytes` or JSON-able data.

```python
@mcp.resource("hub://today", name="today", mime_type="text/markdown")
async def today_resource() -> str: ...
```

## Reading as a client

```python
await client.list_resources()              # -> resources[].uri == "hub://today"
await client.read_resource("hub://today")  # -> contents[0].text (markdown)
```

## hub://today

Heading `# Today, <date>` followed by the daily brief `text` (the same text `get_daily_brief`
returns), cut to at most 25 lines (`TODAY_MAX_LINES`).

## hub://week

`# This week` with a `## Margin` section (free hours, usual, squeezed, overloaded day, blockers,
cheap-to-drop candidates, plans line from `build_week_margin`) and `## Open loops` (graveyard
tasks, overdue rhythms, inbox, triage/margin/squeeze lines from `build_weekly_review`). Empty
sections are omitted.

## hub://rules

`# Standing rules`: one line per Facts ledger fact that has been confirmed (label, where it
lives, confirmed date). Unconfirmed facts are left out.

## Gotchas

- `LedgerMCPServer` only overrides `call_tool`, so resource reads are not written to the exposure
  ledger yet. Add an override of `read_resource` if resources should be audited.
- The `/mcp` endpoint's auth and allowed-host checks apply to resources as to tools.

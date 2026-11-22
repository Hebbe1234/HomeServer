# HomeServer

Personal data hub: collects data from the apps I use (weather, Todoist,
Google Calendar, ...), stores it with history, and exposes it via a REST API
and an MCP server. Home Assistant shows it on tablets around the home.

Design: [docs/superpowers/specs/2026-11-22-homeserver-design.md](docs/superpowers/specs/2026-11-22-homeserver-design.md)

## Workflow

Trunk-based development. Every change is a short-lived branch merged by pull
request, linked to an issue, written test-first, and gated by CI.

## MCP

Read-only MCP server (streamable HTTP) at `/mcp`, with tools `get_weather` and
`source_status`. Connect Claude Code on the LAN:

```sh
claude mcp add --transport http homeserver http://<server>:8000/mcp
```

Then ask for the current weather.

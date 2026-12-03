# ADR MCP server (adr-automation)

Lets Claude work with an Ansys Dynamic Reporting (ADR) server: look inside, publish finished jobs, build report
templates, manage access categories, export reports. Written 27-Nov-2026 against ADR 2025 R2 (25.2, REST 1.1) and
ansys-dynamicreporting-core 0.10.2. Status: offline tests pass; **not yet run against a live server**.

## Install (once, on WS02, PowerShell)
    cd D:\datht\DFE-TECH\adr-automation
    powershell -ExecutionPolicy Bypass -File .\install.ps1
1. Open `adr_mcp_config.json` in Notepad: set `url` (the launcher shows it; a random port changes at each start),
   `username`, `password`. Claude never sees the password; no tool returns it.
2. Switches, all off by default: `allow_write` (publish, tags, templates, categories), `allow_delete`,
   `allow_server_control` (create / start / stop servers). The file is re-read on every call.
3. Quit and restart the Claude desktop app. Then ask Claude: "run adr_status".
Live check without Claude: `.\install.ps1 -NoConfig -LiveTest`

## Tools
| Tool | Does | Changes data |
|---|---|---|
| adr_status | config, server version, ACLs on/off, groups, counts | no |
| adr_query | list items / sessions / datasets / templates / categories with an ADR filter | no |
| adr_get | one object, with text/table payload | no |
| adr_download | save an item's file to disk | writes a local file |
| adr_templates_tree | report templates as a tree | no |
| adr_report_url | URL of a rendered report, optional magic link | no |
| adr_http_get | read any page / REST endpoint (GET) | no |
| adr_publish | session + dataset + items (image, anim, scene, file, table, html, string, tree), tags, categories | yes |
| adr_set_tags | add / remove tags | yes |
| adr_template_save | create / update a template | yes |
| adr_templates_json | export / import a template tree as JSON | export: local file; import: yes |
| adr_report_export | static HTML folder, PDF or PPTX | writes local files |
| adr_categories | list / save / assign / unassign access categories | yes (except list) |
| adr_delete | delete objects (confirm string, allow_delete) | yes, no undo |
| adr_server | status / create / start / stop a local server via the Ansys launcher | start/stop/create |
| adr_users | list / create groups and password-less users of a local database | ensure_group, ensure_user |

Files are only read from / written to `allowed_roots`. Nothing overwrites an existing file.

## Files
`adr_mcp/server.py` tools - `settings.py` config - `selftest.py` health check - `install.ps1` - `requirements.txt` -
`adr_mcp_config.example.json` - `adr-ai-expert/` the matching Claude skill (source copy).

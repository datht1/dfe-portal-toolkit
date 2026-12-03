# dfe-portal-toolkit (private)

Code of DFE-TECH's Sim Data Portal. Operated with the `dfe-simdata-portal` and `adr-ai-expert` skills (repo datht1/datht-skills).

| Folder | What | Working copy on WS02 |
|---|---|---|
| `adr/` | ADR MCP server (adr_mcp 0.1.6), install.ps1, team server scripts (PostgreSQL + HTTPS + supervisor), client_kit (public root CA) | `D:\datht\DFE-TECH\adr-automation\` |
| `showcase/` | public site dfe-tech.co.uk: builder, Pages Functions (login, groups, R2 private cases, admin), account tool, R2 sync, deploy, tests (80 + 50) | `D:\datht\DFE-TECH\Marketing\SimData_Portal\showcase\` |

Never committed (see .gitignore): any `secrets/` or `instance/` folder, `adr_mcp_config.json` (copy the `.example`), PostgreSQL
binaries, builds, scratch, logs, `.dev.vars`. Run a secret scan before every push.

When a script's command line, cases.json fields, the D1 schema, routes, Cloudflare resources or the test counts change,
update the `dfe-simdata-portal` skill references in the same session.

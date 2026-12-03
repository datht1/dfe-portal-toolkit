# DFE-TECH Simulation Hub: ADR team server

The team server is an Ansys Dynamic Reporting 2025 R2 (ADR 25.2) server that runs on PostgreSQL, serves HTTPS, uses its own secret key and has no stock accounts. It runs on WS02 now and can move to another machine.

Folder: `D:\datht\DFE-TECH\adr-automation\team_server\`

| File | What it is |
|---|---|
| `team_server.json` | Host settings: name, ports, LAN access. No secrets. |
| `team_server_setup.py` | `setup`, `start`, `stop`, `status`, `check` |
| `team_server_move.py` | `backup`, `restore <folder>`. Use these to move to another machine. |
| `get_postgres.py` | Downloads the PostgreSQL 17 binaries from EDB and checks the SHA-256. |
| `pgsql\` | PostgreSQL 17.12 binaries. Not installed as a service, so no admin rights are needed. |
| `instance\pgdata\` | The PostgreSQL database cluster. It listens on 127.0.0.1:54329 only. |
| `instance\adr_db\` | The ADR server folder: `nexus.conf`, media, nginx, the secret key file `view_report.nexdb`. |
| `instance\certs\` | `dfe_tech_root_ca.crt`, the DFE-TECH root certificate (valid 10 years), and `server.crt` / `server.key`. The server certificate is signed by that root, is valid 825 days, and covers WS02, ws02, 192.168.1.30, localhost and 127.0.0.1. The root's private key is in `instance\secrets\`. |
| `client_kit\` | What each PC needs to trust the server: the root certificate, `install_dfe_certificate.cmd` and `README.txt`. |
| `set_admin_password.cmd` | Double-click on WS02 to set your own `dfe_admin` password. |
| `instance\secrets\team_secrets.json` | All passwords and the Django secret key. Only the Windows user who ran setup can read it. |
| `instance\backups\` | Backups made with `team_server_move.py backup`. |

Run every command with `C:\venvs\adrmcp\Scripts\python.exe` from this folder. Any Python 3.10 or later with `requests` and `cryptography` also works.

## Accounts

| Login | Role | Password |
|---|---|---|
| `dfe_admin` | Superuser. Use it for `/admin/`: users, groups, passwords. | `admin_password` in team_secrets.json |
| `adr_service` | Login for the ADR MCP tools. Member of the group engineers. | `service_password` in team_secrets.json |
| `nexus` | Stock account (password `cei`). | Disabled: no usable password and inactive |

To give someone a personal login, sign in as `dfe_admin` at `/admin/`, or use the ADR tool `adr_users`. Then put them in `engineers` or `sales`.

## Daily use
- Address: `https://WS02:8443/`, or `https://192.168.1.30:8443/`.
- **To remove the "Not secure" warning,** do this once on each PC: copy `client_kit\`, double-click `install_dfe_certificate.cmd` and answer Yes. Then reopen the browser. No admin rights are needed.
  - This trusts the DFE-TECH root certificate, so a renewed server certificate needs nothing new on the PCs.
  - For Firefox, see `client_kit\README.txt`.
  - If the company has its own certificate authority, set `cert_file` and `key_file` in `team_server.json` instead, then run `setup` again.
- **New server certificate:** run `python team_server_setup.py renew-cert`. It signs a new certificate with the same root and restarts ADR. Do this before the 825 days run out, or after changing `server_hostname` / `extra_names`.
- **Passwords:**
  - `set_admin_password.cmd` sets your own `dfe_admin` password. Run it on WS02 as datht1.
  - For any other account, run `python team_server_setup.py set-password <user>`.
  - The password is typed only in that window. It is never shown or logged, and `team_secrets.json` is updated with it.
- The server runs from the Task Scheduler task **DFE ADR team server**. It runs as the Windows user who ran setup (datht1 on WS02), starts one minute after that user logs on, and has no time limit.
  - To start it by hand, run `python team_server_setup.py start`. To stop it, run `stop`.
  - `status` and `check` show its state.
- Other PCs can reach the server only through a Windows firewall rule. Run this once in an administrator PowerShell:

  ```
  New-NetFirewallRule -DisplayName "DFE ADR team server HTTPS 8443" -Direction Inbound -Protocol TCP -LocalPort 8443 -Action Allow -Profile Domain,Private
  ```

  PostgreSQL needs no rule. It only listens on 127.0.0.1.

## Connecting the ADR MCP tools
The tools have one config file: `D:\datht\DFE-TECH\adr-automation\adr_mcp_config.json`. To point them at the team server:

1. Set `url` to `https://WS02:8443`.
2. Set `username` to `adr_service`.
3. Set `password` to the `service_password` from `team_secrets.json`. Copy it file to file; do not paste it into a chat.
4. Make Python trust the server: set the user environment variable `REQUESTS_CA_BUNDLE` to `D:\datht\DFE-TECH\adr-automation\team_server\instance\certs\dfe_tech_root_ca.crt`.
5. Restart the Claude app.

The demo server keeps working with its old config. Keep a copy of the old config file so you can switch back.

## Backups
Run `python team_server_move.py backup`. It writes `instance\backups\<timestamp>\`, which holds:
- the database dump;
- the media files;
- the secret key and the admin and service passwords.

Copy backups to another disk. For a nightly backup at 02:00, run this once:

```
schtasks /Create /TN "DFE ADR team server backup" /SC DAILY /ST 02:00 /TR "\"C:\venvs\adrmcp\Scripts\python.exe\" \"D:\datht\DFE-TECH\adr-automation\team_server\team_server_move.py\" backup"
```

Old backups are not deleted automatically.

## Moving to another machine
The backup → setup → restore path was tested on WS02 on 01-Dec-2026. A second instance on other ports (`restore_test.json`) was restored from a backup of the real server. The restored accounts kept working with the carried passwords, and all checks passed.

All scripts accept `--config <file>`, so a second instance can be tested next to the real one. Give it its own `base_dir`, ports and `task_name`.

1. On the new machine:
   1. Install Ansys 2025 R2 with ADR (same version).
   2. Copy this folder without `instance\`.
   3. Run `python get_postgres.py`, or copy `pgsql\` across.
2. Edit `team_server.json` on the new machine:
   - set `server_hostname` and `extra_names` to the new machine's DNS name and IP;
   - set `cert_file` and `key_file` if you have a company certificate.
3. Run `python team_server_setup.py setup` on the new machine. This creates an empty server with new database passwords.
4. On WS02, run `python team_server_move.py backup`, then copy the backup folder to the new machine. It holds secrets, so treat it like a password file.
5. On the new machine, run `python team_server_move.py restore <backup folder>`. This loads the database and media, keeps the old admin and service passwords and the secret key, starts the server and runs the checks.
6. Add the firewall rule and the logon task on the new machine.
7. Change `url` in `adr_mcp_config.json`.
8. Stop the WS02 instance: `python team_server_setup.py stop`.

## What `setup` does (idempotent)
1. It generates the secrets, or keeps the existing ones.
2. It sets up PostgreSQL:
   - `initdb` with scram-sha-256, listening on 127.0.0.1:54329 only;
   - starts it;
   - creates the role and database `dfe_adr`.
3. It creates the certificate. A company certificate is used instead if one is configured.
4. It configures ADR:
   - `adr_launcher252 create`, then `save_config` (HTTPS port 8443, ACLs on, remote access as configured, iframes off);
   - writes the database URL into `nexus.conf`;
   - writes the own secret key into `view_report.nexdb`.
5. It runs `adr_launcher252 migrate`, which creates the schema in PostgreSQL. ADR then creates the stock `nexus`/`cei` superuser.
6. It sets up the accounts: creates `dfe_admin` and `adr_service`, and disables `nexus`.
7. It starts ADR and runs the checks:
   - HTTPS answers with the certificate verified;
   - plain HTTP gets no page;
   - `dfe_admin` and `adr_service` can sign in, and `nexus`/`cei` is refused;
   - the ADR Python client connects and reports ACLs on.

## Known limits
- Nothing runs as a Windows service. The server runs while the Windows user is logged on, through the logon task.
- PCs warn about the certificate until `client_kit` is installed on them.
- `nexus.conf` holds the PostgreSQL password, as ADR requires. The `instance\` folder is restricted to the setup user.
- Upgrading ADR (26.1 or later) has not been checked against this setup: licences, access lists and migration. Make a backup first.

## Access over Tailscale (added 03-Dec-2026)
- WS02 on the tailnet: **https://ws02.tail87b0f0.ts.net:8443** (MagicDNS) or https://100.74.207.43:8443.
  Both names are in the server certificate and in the trusted origins (browser login checked: 302 on every name).
- Each remote PC needs: (1) Tailscale installed and signed in to the same tailnet; (2) the DFE-TECH root certificate once
  (`client_kit\install_dfe_certificate.cmd`), otherwise the browser shows "Not secure".
- Firewall: the 8443 rule covers Domain + Private; Windows classes the Tailscale adapter as Private, so no new rule.
- Tailscale on WS02 runs under the Windows account `datht` (not `datht1`). Turn on **Run unattended** in that account's
  Tailscale menu, otherwise the tailnet link drops when `datht` signs out.
- If the tailnet IP or name ever changes: edit `extra_names` in team_server.json, then `team_server_setup.py renew-cert`.
- Tailnet ACLs (admin console) decide who can reach WS02:8443; keep them to staff devices.

## Self-healing (added 03-Dec-2026)
- The task runs `pythonw.exe` (no console window, hidden task). Before, a visible console was closed by hand and the
  server went down (03-Dec 11:32).
- `serve` supervises PostgreSQL and ADR every 10 s and restarts both if either dies without a `stop` request
  (`instance\stop.flag`); at most 6 restarts per hour. Log: `instance\serve.log`. Tested: PostgreSQL killed, back in <30 s.
- After changing team_server_setup.py: `team_server_setup.py reinstall-task` (re-registers the task, restarts, checks).
- Limit: the task starts at logon of datht1 (interactive). If datht1 signs out, the server stops; it starts again at
  the next logon. Running without a signed-in user needs an admin to change the task to "run whether user is logged on or not".

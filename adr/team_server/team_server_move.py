"""Back up the DFE-TECH ADR team server, or restore a backup on a (new) machine.

    python team_server_move.py backup                  # -> <base>\\backups\\<timestamp>\\  (server may keep running)
    python team_server_move.py restore <backup_folder> # on the new machine, AFTER `team_server_setup.py setup`

A backup holds: the PostgreSQL dump (pg_dump custom format), the ADR media folder, the Django secret key and the
ADR admin/service passwords (team_secrets.json - so the restored accounts keep working). The backup folder is
readable by the current Windows user only. Treat it like a password file. Nothing secret is printed.
Restore replaces the target database content and media; the target keeps its own PostgreSQL passwords,
certificate and host settings.
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

import team_server_setup as ts


def backup(cfg: dict) -> Path:
    sec = ts.get_secrets(cfg)
    out = Path(cfg["base_dir"]) / "backups" / time.strftime("%Y%m%d_%H%M%S")
    out.mkdir(parents=True)
    ts.restrict_to_user(out)
    ts.pg_start(cfg)
    ts.run([ts.pg(cfg, "pg_dump"), "-h", "127.0.0.1", "-p", str(cfg["pg_port"]), "-U", "postgres", "-Fc",
            "-f", str(out / "db.dump"), cfg["db_name"]], env=ts.pg_env(cfg, sec), timeout=7200)
    media = Path(cfg["adr_db"]) / "media"
    if media.exists():
        shutil.copytree(media, out / "media")
    for f in (Path(cfg["cert_dir"]) / ts.CA_NAME, Path(cfg["base_dir"]) / "secrets" / "dfe_tech_root_ca.key"):
        if f.exists():   # the DFE-TECH root CA moves with the server, so the PCs that trust it need nothing new
            shutil.copy2(f, out / f.name)
    keep = {k: sec[k] for k in ("admin_password", "service_password", "django_secret_key")}
    (out / "team_secrets_carry.json").write_text(json.dumps(keep, indent=1), encoding="utf-8")
    files = [f for f in out.rglob("*") if f.is_file()]
    manifest = {"created": time.strftime("%Y-%m-%d %H:%M:%S"), "db_name": cfg["db_name"], "server_name": cfg["server_name"],
                "files": len(files), "mb": round(sum(f.stat().st_size for f in files) / 1e6, 1),
                "media_files": sum(1 for f in files if "media" in f.parts)}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    ts.log(f"backup written: {out} ({manifest['mb']} MB, {manifest['media_files']} media files)")
    return out


def restore(cfg: dict, src: Path) -> None:
    sec = ts.get_secrets(cfg)
    if not (src / "db.dump").exists():
        raise RuntimeError(f"{src} has no db.dump")
    ts.adr_stop(cfg)                     # the scheduled task then stops PostgreSQL too
    ts.wait_task_stopped(cfg)
    ts.pg_start(cfg)
    ts.run([ts.pg(cfg, "pg_restore"), "-h", "127.0.0.1", "-p", str(cfg["pg_port"]), "-U", "postgres",
            "-d", cfg["db_name"], "--clean", "--if-exists", "--no-owner", f"--role={cfg['db_user']}",
            str(src / "db.dump")], env=ts.pg_env(cfg, sec), timeout=7200)
    media = Path(cfg["adr_db"]) / "media"
    if (src / "media").exists():
        if media.exists():
            shutil.move(str(media), str(media) + time.strftime("_before_restore_%Y%m%d_%H%M%S"))
        shutil.copytree(src / "media", media)
    carry = json.loads((src / "team_secrets_carry.json").read_text(encoding="utf-8"))
    sec.update(carry)                       # restored accounts keep their passwords; same Django secret key
    Path(cfg["secrets_file"]).write_text(json.dumps(sec, indent=1), encoding="utf-8")
    (Path(cfg["adr_db"]) / "view_report.nexdb").write_text(sec["django_secret_key"] + "\n", encoding="utf-8")
    if (src / ts.CA_NAME).exists() and (src / "dfe_tech_root_ca.key").exists() and not cfg["cert_file"]:
        shutil.copy2(src / ts.CA_NAME, Path(cfg["cert_dir"]) / ts.CA_NAME)
        shutil.copy2(src / "dfe_tech_root_ca.key", Path(cfg["base_dir"]) / "secrets" / "dfe_tech_root_ca.key")
        ts.restrict_to_user(Path(cfg["base_dir"]) / "secrets" / "dfe_tech_root_ca.key")
        ts.make_cert(cfg, force=True)   # server certificate for THIS machine's names, signed by the same CA
    ts.pg_stop(cfg)
    ts.task_run(cfg); ts.wait_https(cfg)
    crt = cfg["cert_file"] or str(Path(cfg["cert_dir"]) / "server.crt")
    print(json.dumps({"check": ts.check(cfg, sec, crt)}, indent=1))


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] not in ("backup", "restore"):
        print(__doc__); return 2
    conf = sys.argv[sys.argv.index("--config") + 1] if "--config" in sys.argv else str(ts.HERE / "team_server.json")
    cfg = ts.load_cfg(conf)
    if sys.argv[1] == "backup":
        backup(cfg)
    else:
        restore(cfg, Path(sys.argv[2]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

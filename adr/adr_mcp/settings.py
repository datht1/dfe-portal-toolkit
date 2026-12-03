"""Configuration for the ADR MCP server.

The config file holds the ADR login so that the password never passes through the chat.
Location: env ADR_MCP_CONFIG, else <toolkit>/adr_mcp_config.json. Env ADR_MCP_PASSWORD overrides the file.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

TOOLKIT = Path(__file__).resolve().parent.parent
DEFAULTS = {
    "url": "http://127.0.0.1:8000",
    "username": "",
    "password": "",
    "allow_write": False,            # publish / edit tags / templates / categories
    "allow_delete": False,           # adr_delete
    "allow_server_control": False,   # adr_server start / stop / create
    "allowed_roots": ["D:\\datht"],  # files may only be read from / written to these folders
    "cei_bin": "C:\\Program Files\\ANSYS Inc\\v252\\CEI\\bin",
    "ansys_version": 252,
    "default_source": "Claude ADR MCP",
}


def config_path() -> Path:
    return Path(os.environ.get("ADR_MCP_CONFIG") or (TOOLKIT / "adr_mcp_config.json"))


def load() -> dict:
    cfg = dict(DEFAULTS)
    p = config_path()
    cfg["_config_file"] = str(p)
    cfg["_config_found"] = p.is_file()
    if p.is_file():
        with open(p, "r", encoding="utf-8-sig") as f:
            cfg.update(json.load(f))
    if os.environ.get("ADR_MCP_PASSWORD"):
        cfg["password"] = os.environ["ADR_MCP_PASSWORD"]
    if os.environ.get("ADR_MCP_URL"):
        cfg["url"] = os.environ["ADR_MCP_URL"]
    cfg["url"] = str(cfg["url"]).rstrip("/")
    return cfg


def public(cfg: dict) -> dict:
    """Config without the secret, safe to return to the model."""
    out = {k: v for k, v in cfg.items() if k != "password"}
    out["password_set"] = bool(cfg.get("password"))
    return out


def check_path(cfg: dict, path: str, must_exist: bool = True) -> Path:
    p = Path(path).expanduser().resolve()
    roots = [Path(r).resolve() for r in cfg.get("allowed_roots", [])]
    if not any(p == r or r in p.parents for r in roots):
        raise ValueError(f"Path {p} is outside the allowed folders {cfg.get('allowed_roots')}. "
                         "Move the file there or add the folder to allowed_roots in the config file.")
    if must_exist and not p.exists():
        raise ValueError(f"Path does not exist: {p}")
    return p

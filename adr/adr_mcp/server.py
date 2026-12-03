"""ADR MCP server (stdio).

Tools let an agent inspect an Ansys Dynamic Reporting server, publish results into it,
manage report templates, categories (access levels) and exports.

Works with the MCP Python SDK 1.x (FastMCP) and 2.x (MCPServer).
The ADR login comes from the config file (see settings.py); it is never returned by a tool.
"""
from __future__ import annotations

import csv
import io
import json
import os
import platform
import re
import contextlib
import subprocess
import sys
import threading
import urllib.parse
from pathlib import Path
from typing import Any, Optional

try:  # MCP SDK 2.x
    from mcp.server.mcpserver import MCPServer as _Server
except Exception:  # MCP SDK 1.x
    from mcp.server.fastmcp import FastMCP as _Server
from mcp.types import ToolAnnotations

from . import __version__, settings

mcp = _Server("adr_mcp")

RO = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
WR = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)
DEL = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False)

KINDS = ("item", "session", "dataset", "template", "category")
ITEM_TYPES = ("image", "anim", "scene", "file", "table", "html", "string", "tree")
_srv_cache: dict = {}


# ----------------------------------------------------------------------------- helpers
def _ro():
    from ansys.dynamicreporting.core.utils import report_objects
    return report_objects


def _rs():
    from ansys.dynamicreporting.core.utils import report_remote_server
    return report_remote_server


def _cfg() -> dict:
    return settings.load()


def _server(cfg: Optional[dict] = None):
    cfg = cfg or _cfg()
    if not cfg.get("username") or not cfg.get("password"):
        raise RuntimeError(
            f"No ADR login configured. Ask the user to put username and password into {cfg['_config_file']} "
            "(copy adr_mcp_config.example.json). Claude must not ask for the password in chat.")
    key = (cfg["url"], cfg["username"])
    srv = _srv_cache.get(key)
    if srv is None:
        srv = _rs().Server(url=cfg["url"], username=cfg["username"], password=cfg["password"])
        try:
            srv.validate()
        except Exception as e:
            raise RuntimeError(
                f"Cannot reach or log in to the ADR server at {cfg['url']} ({type(e).__name__}: {e}). "
                "Check that the server is running (adr_server op=status), the URL/port in the config file "
                "(the port changes when the launcher uses a random port) and the login.") from e
        _srv_cache[key] = srv
    # A file download makes the server set a session cookie; with that cookie present every later write is
    # rejected with "CSRF token missing". The tools authenticate each request by login, so drop cookies.
    try:
        srv._http_session.cookies.clear()
    except Exception:
        pass
    return srv


def _cls(kind: str):
    ro = _ro()
    m = {"item": ro.ItemREST, "session": ro.SessionREST, "dataset": ro.DatasetREST,
         "template": ro.TemplateREST, "category": ro.ItemCategoryREST}
    if kind not in m:
        raise ValueError(f"kind must be one of {KINDS}")
    return m[kind]


def _need(cfg: dict, flag: str, what: str) -> None:
    if not cfg.get(flag):
        raise PermissionError(
            f"{what} is switched off. The user must set \"{flag}\": true in {cfg['_config_file']} "
            "(then no restart is needed; the file is re-read on every call).")


def _summ(o: Any, kind: str) -> dict:
    d: dict = {"guid": str(getattr(o, "guid", ""))}
    if kind == "item":
        d.update(name=o.name, type=o.type, tags=o.get_tags(), source=o.source, sequence=o.sequence,
                 date=str(o.date), session=str(o.session), dataset=str(o.dataset),
                 categories=sorted(o.categories) if getattr(o, "categories", None) else [])
        if o.type in ("image", "anim", "scene", "file"):
            d["width"], d["height"] = o.width, o.height
    elif kind == "session":
        d.update(application=o.application, version=o.version, hostname=o.hostname, platform=o.platform,
                 date=str(o.date), tags=o.get_tags())
    elif kind == "dataset":
        d.update(filename=o.filename, dirname=o.dirname, format=o.format, numparts=o.numparts,
                 numelements=o.numelements, tags=o.get_tags())
    elif kind == "template":
        d.update(name=o.name, report_type=o.report_type, item_filter=o.item_filter, master=o.master,
                 parent=str(o.parent) if o.parent else None, children=[str(c) for c in o.children],
                 tags=o.get_tags(), date=str(o.date))
    elif kind == "category":
        d.update(name=o.name, owners=sorted(o.owners or []), viewers=sorted(o.viewers or []),
                 changers=sorted(o.changers or []), deleters=sorted(o.deleters or []))
    return d


def _out(obj: Any) -> str:
    return json.dumps(obj, indent=1, default=str, ensure_ascii=False)


def _err(e: Exception) -> str:
    return _out({"error": f"{type(e).__name__}: {e}"})


def _apply_tags(obj: Any, tags: Optional[dict]) -> None:
    for k, v in (tags or {}).items():
        if not re.fullmatch(r"[A-Za-z0-9_.\-]+", str(k)):
            raise ValueError(f"Tag name '{k}' may only contain letters, digits, _ . -")
        obj.add_tag(str(k), None if v in (None, "", True) else str(v))


def _table_payload(spec: dict, cfg: dict) -> dict:
    """Build the ADR table dict from rows or a CSV file. Numeric tables become float arrays, others byte strings."""
    import numpy

    rows, cols, rlbl = spec.get("rows"), spec.get("columns"), spec.get("row_labels")
    if spec.get("path"):
        p = settings.check_path(cfg, spec["path"])
        with open(p, newline="", encoding="utf-8-sig") as f:
            data = [r for r in csv.reader(f) if r]
        if spec.get("csv_header", True):
            cols, data = data[0], data[1:]
        if spec.get("csv_row_labels", False):
            rlbl = [r[0] for r in data]
            data = [r[1:] for r in data]
            cols = cols[1:] if cols and len(cols) == len(data[0]) + 1 else cols
        rows = data
    if not rows:
        raise ValueError("table item needs 'rows' (list of lists) or 'path' (CSV file)")
    try:
        arr = numpy.array([[float(v) for v in r] for r in rows], dtype="f8")
    except (TypeError, ValueError):
        width = max(len(str(v).encode("utf-8")) for r in rows for v in r)
        arr = numpy.array([[str(v).encode("utf-8") for v in r] for r in rows], dtype=f"|S{max(width, 1)}")
    out = {"array": arr, "rowlbls": rlbl, "collbls": cols, "title": spec.get("title")}
    out.update(spec.get("table_options") or {})  # e.g. plot, xaxis, format, plot_title ...
    return out


def _png_bytes(path: Path) -> bytes:
    """ADR's pure-Python image path only reads PNG; convert anything else with Pillow."""
    if path.suffix.lower() == ".png":
        return path.read_bytes()
    from PIL import Image

    buf = io.BytesIO()
    Image.open(path).convert("RGBA").save(buf, "PNG")
    return buf.getvalue()


# ----------------------------------------------------------------------------- read tools
@mcp.tool(name="adr_status", annotations=RO)
def adr_status() -> str:
    """Check the ADR MCP set-up and the ADR server. Always call this first.

    Returns the config in use (without the password), whether the server answers, its version,
    REST protocol, whether access-control lists (ACLs) are on, the logged-in user's groups and
    object counts. Explains what to fix when something is missing."""
    cfg = _cfg()
    out: dict = {"adr_mcp_version": __version__, "python": sys.version.split()[0],
                 "config": settings.public(cfg)}
    try:
        import ansys.dynamicreporting.core as adr
        out["client_version"] = getattr(adr, "__version__", "?")
        srv = _server(cfg)
        out["server"] = {"url": cfg["url"], "api_version": srv.api_version, "name": srv.get_server_name(),
                         "acls_enabled": bool(srv.acls_enabled), "user_groups": srv.get_user_groups()}
        if out["server"]["acls_enabled"] and not out["server"]["user_groups"]:
            out["warning"] = _NO_GROUP_MSG
        ro = _ro()
        out["counts"] = {k: len(srv.get_object_guids(objtype=_cls(k))) for k in ("item", "session", "dataset", "template")}
        try:
            import requests
            r = requests.get(cfg["url"] + "/about", timeout=10)
            m = re.search(r"License:\s*(\S+)", re.sub(r"(?s)<[^>]+>", " ", r.text))
            out["server"]["about_license"] = m.group(1) if m else "not shown"
        except Exception:
            pass
        _ = ro
        out["ok"] = True
    except Exception as e:
        out["ok"] = False
        out["problem"] = f"{type(e).__name__}: {e}"
    return _out(out)


@mcp.tool(name="adr_query", annotations=RO)
def adr_query(kind: str = "item", query: str = "", limit: int = 50, offset: int = 0) -> str:
    """List ADR objects, newest database order, with paging.

    kind: item | session | dataset | template | category.
    query: ADR filter string made of stanzas 'A|<field>|<op>|<value>;' (A = and, O = or).
      Item fields: i_name, i_type, i_tags, i_src, i_date, i_guid, i_seq; session: s_app, s_ver, s_host,
      s_plat, s_date, s_tags, s_guid; dataset: d_name, d_dir, d_fmt, d_tags, d_guid; template: t_name, t_tags, t_guid, t_types.
      Operators: cont (contains), ncont, eq, neq, gt, gte, lt, lte.
      Examples: 'A|i_type|cont|scene;'   'A|i_tags|cont|project=P123;A|i_type|cont|image;'
    Returns {total, count, offset, has_more, objects:[summaries]}. Use adr_get for one object's detail."""
    try:
        srv = _server()
        objs = srv.get_objects(objtype=_cls(kind), query=query or None)
        total = len(objs)
        page = objs[offset: offset + max(1, min(limit, 500))]
        return _out({"kind": kind, "query": query, "total": total, "count": len(page), "offset": offset,
                     "has_more": offset + len(page) < total, "objects": [_summ(o, kind) for o in page]})
    except Exception as e:
        return _err(e)


@mcp.tool(name="adr_get", annotations=RO)
def adr_get(kind: str, guid: str, payload_chars: int = 2000) -> str:
    """Get one ADR object by GUID. For items of type string/html/table/tree the payload is included
    (text truncated to payload_chars; tables as labels + first rows). For file-type items use adr_download."""
    try:
        srv = _server()
        o = srv.get_object_from_guid(guid, objtype=_cls(kind))
        if o is None:
            return _out({"error": f"No {kind} with guid {guid}. Use adr_query to find valid GUIDs."})
        d = _summ(o, kind)
        if kind == "template":
            d["params"] = json.loads(o.params or "{}")
        if kind == "item" and o.type in ("string", "html", "table", "tree"):
            p = o.get_payload_content()
            if o.type == "table" and isinstance(p, dict):
                arr = p.get("array")
                d["table"] = {k: v for k, v in p.items() if k != "array"}
                d["table"]["shape"] = list(getattr(arr, "shape", []))
                try:
                    d["table"]["first_rows"] = [[x.decode() if isinstance(x, bytes) else float(x) for x in r] for r in arr[:8]]
                except Exception:
                    d["table"]["first_rows"] = str(arr)[:payload_chars]
            else:
                s = p if isinstance(p, str) else json.dumps(p, default=str)
                d["payload"] = s[:payload_chars]
                d["payload_truncated"] = len(s) > payload_chars
        return _out(d)
    except Exception as e:
        return _err(e)


@mcp.tool(name="adr_download", annotations=WR)
def adr_download(guid: str, out_path: str) -> str:
    """Save the file of an image / anim / scene / file item to out_path (inside the allowed folders;
    refuses to overwrite). Returns the path and size."""
    try:
        cfg = _cfg()
        srv = _server(cfg)
        p = settings.check_path(cfg, out_path, must_exist=False)
        if p.exists():
            return _out({"error": f"{p} exists. Choose a new file name."})
        o = srv.get_object_from_guid(guid, objtype=_ro().ItemREST)
        if o is None or o.type not in ("image", "anim", "scene", "file"):
            return _out({"error": "Item not found or it has no file payload."})
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "wb") as f:
            code = srv.get_file(o, f)
        return _out({"saved": str(p), "bytes": p.stat().st_size, "http_status": code, "type": o.type})
    except Exception as e:
        return _err(e)


@mcp.tool(name="adr_templates_tree", annotations=RO)
def adr_templates_tree(root_guid: str = "", with_params: bool = False) -> str:
    """Show report templates as a tree: name, guid, report_type (Layout:... / Generator:...), item filter, children.
    Without root_guid lists every top-level report. with_params adds each template's params JSON
    (HTML header text, properties, layout options)."""
    try:
        srv = _server()
        allt = {str(t.guid): t for t in srv.get_objects(objtype=_ro().TemplateREST)}

        def node(g: str, depth: int = 0) -> dict:
            t = allt.get(g)
            if t is None:
                return {"guid": g, "missing": True}
            n = {"name": t.name, "guid": g, "report_type": t.report_type, "item_filter": t.item_filter, "tags": t.get_tags()}
            if with_params:
                n["params"] = json.loads(t.params or "{}")
            if t.children and depth < 12:
                n["children"] = [node(str(c), depth + 1) for c in t.children]
            return n

        roots = [root_guid] if root_guid else [g for g, t in allt.items() if t.master or not t.parent]
        return _out({"count_all": len(allt), "reports": [node(g) for g in roots]})
    except Exception as e:
        return _err(e)


@mcp.tool(name="adr_report_url", annotations=RO)
def adr_report_url(template_guid: str, item_filter: str = "", magic_link: bool = False, max_age_s: int = 86400) -> str:
    """Build the browser URL that renders a report (a top-level template).

    item_filter adds an extra ADR query on top of the template's own filters, e.g. 'A|i_tags|cont|project=P123;'.
    magic_link=True appends a signed token so the link opens without a login as the configured user for
    max_age_s seconds - treat such a link as a password and share it only on the user's instruction."""
    try:
        srv = _server()
        url = srv.build_url_with_query(template_guid, {"usemenus": "on"}, item_filter=item_filter or None)
        out = {"url": url}
        if magic_link:
            srv.magic_token = srv.generate_magic_token(max_age=max_age_s)
            out["magic_url"] = srv.get_url_with_magic_token(url)
            out["expires_in_s"] = max_age_s
        return _out(out)
    except Exception as e:
        return _err(e)


@mcp.tool(name="adr_http_get", annotations=RO)
def adr_http_get(path: str, max_chars: int = 4000, raw_html: bool = False) -> str:
    """Read any page or REST endpoint of the ADR server with the configured login (GET only) - for exploring.

    path starts with '/', e.g. '/about', '/api/', '/item/api_list/', '/reports/api_list/', '/item/categories/'.
    JSON is returned as is; HTML is reduced to visible text plus the list of links unless raw_html=True."""
    try:
        if not path.startswith("/") or "api_stop_local" in path or "logout" in path:
            return _out({"error": "path must start with '/' and may not be a stop/logout endpoint."})
        srv = _server()
        r = srv._http_session.get(srv.get_URL() + path, auth=srv.get_auth(), timeout=60)
        ct = r.headers.get("content-type", "")
        body = r.text
        out: dict = {"status": r.status_code, "content_type": ct, "final_url": r.url, "length": len(body)}
        if "html" in ct and not raw_html:
            links = sorted(set(re.findall(r'href="(/[^"#]*)"', body)))[:80]
            text = re.sub(r"(?is)<(script|style).*?</\1>", " ", body)
            text = re.sub(r"(?s)<[^>]+>", " ", text)
            body = re.sub(r"\s+", " ", text).strip()
            out["links"] = links
        out["body"] = body[:max_chars]
        out["truncated"] = len(body) > max_chars
        return _out(out)
    except Exception as e:
        return _err(e)


# ----------------------------------------------------------------------------- write tools
@mcp.tool(name="adr_publish", annotations=WR)
def adr_publish(items: list[dict], session: Optional[dict] = None, dataset: Optional[dict] = None,
                common_tags: Optional[dict] = None, categories: Optional[list[str]] = None,
                dry_run: bool = False) -> str:
    """Publish a finished job into ADR: one session + one dataset + any number of items.

    items: list of {name, type, ...} with type one of image | anim | scene | file | table | html | string | tree.
      image/anim/scene/file: 'path' = file on this computer (png/jpg -> image, mp4 -> anim, avz/glb/csf/ply/stl/scdoc -> scene).
      table: 'rows' (list of lists) + optional 'columns', 'row_labels', 'title', 'table_options' (ADR table
             properties such as {"plot": "line", "xaxis": "Time"}), or 'path' to a CSV ('csv_header', 'csv_row_labels').
      html / string: 'text'.   tree: 'tree' (ADR tree: list of {key, name, value, children}).
      Optional per item: 'tags' {k: v}, 'sequence' (int, e.g. time step), 'source', 'categories' [names].
    session: {application, version, hostname, platform, tags{}} - the tool/run that made the data.
    dataset: {filename, dirname, format, numparts, numelements, tags{}} - the simulation file.
    common_tags: tags put on every item (e.g. {"project": "P123", "customer": "ACME", "solver": "Fluent"}).
    categories: category names put on every item (access control; names must exist, see adr_categories).
    dry_run=True validates files and specs without sending anything.
    Returns the new GUIDs. Needs "allow_write": true in the config file."""
    try:
        cfg = _cfg()
        ro = _ro()
        if not items:
            return _out({"error": "items is empty"})
        prepared = []
        for i, spec in enumerate(items):
            t = spec.get("type")
            if t not in ITEM_TYPES:
                raise ValueError(f"items[{i}].type must be one of {ITEM_TYPES}")
            entry = {"spec": spec, "type": t}
            if t in ("image", "anim", "scene", "file"):
                entry["path"] = settings.check_path(cfg, spec.get("path", ""))
                entry["bytes"] = entry["path"].stat().st_size
            elif t == "table":
                entry["table"] = _table_payload(spec, cfg)
            elif t in ("html", "string") and not isinstance(spec.get("text"), str):
                raise ValueError(f"items[{i}] needs 'text'")
            elif t == "tree" and not isinstance(spec.get("tree"), list):
                raise ValueError(f"items[{i}] needs 'tree' (list)")
            prepared.append(entry)
        plan = [{"name": e["spec"].get("name", f"item {n}"), "type": e["type"], "file": str(e.get("path", "")),
                 "bytes": e.get("bytes")} for n, e in enumerate(prepared)]
        if dry_run:
            return _out({"dry_run": True, "would_publish": plan})
        _need(cfg, "allow_write", "Publishing")
        srv = _server(cfg)

        s = ro.SessionREST()
        sd = session or {}
        s.application = sd.get("application", "Claude agent")
        s.version = str(sd.get("version", __version__))
        s.hostname = sd.get("hostname", platform.node())
        s.platform = sd.get("platform", platform.system().lower())
        _apply_tags(s, sd.get("tags"))
        d = ro.DatasetREST()
        dd = dataset or {}
        d.filename = dd.get("filename", "unspecified")
        d.dirname = dd.get("dirname", "")
        d.format = dd.get("format", "unspecified")
        d.numparts = int(dd.get("numparts", 0))
        d.numelements = int(dd.get("numelements", 0))
        _apply_tags(d, dd.get("tags"))
        srv.set_default_session(s)
        srv.set_default_dataset(d)

        objs, opened = [], []
        for n, e in enumerate(prepared):
            spec = e["spec"]
            it = srv.create_item(name=spec.get("name", f"item {n}"),
                                 source=spec.get("source", cfg.get("default_source", "Claude ADR MCP")),
                                 sequence=int(spec.get("sequence", 0)))
            t = e["type"]
            if t == "image":
                it.set_payload_image(_png_bytes(e["path"]))
            elif t == "anim":
                it.set_payload_animation(str(e["path"]))
            elif t == "scene":
                it.set_payload_scene(str(e["path"]))
            elif t == "file":
                it.set_payload_file(str(e["path"]))
            elif t == "table":
                it.set_payload_table(e["table"])
            elif t == "html":
                it.set_payload_html(spec["text"])
            elif t == "string":
                it.set_payload_string(spec["text"])
            elif t == "tree":
                it.set_payload_tree(spec["tree"])
            if getattr(it, "fileobj", None) is not None and t != "image":
                opened.append(it.fileobj)
            _apply_tags(it, common_tags)
            _apply_tags(it, spec.get("tags"))
            cats = list(categories or []) + list(spec.get("categories") or [])
            if cats:
                it.categories = cats
            objs.append(it)
        want_cats = {str(o.guid): sorted(o.categories) for o in objs if getattr(o, "categories", None)}
        if want_cats and not srv.get_user_groups():
            for f in opened:
                try:
                    f.close()
                except Exception:
                    pass
            return _out({"ok": False, "error": _NO_GROUP_MSG + " Nothing was sent."})
        try:
            code = srv.put_objects(objs)
        finally:
            for f in opened:
                try:
                    f.close()
                except Exception:
                    pass
        ok = code == 200
        res = {"ok": ok, "http_status": code, "session_guid": str(s.guid), "dataset_guid": str(d.guid),
               "items": [{"name": o.name, "type": o.type, "guid": str(o.guid)} for o in objs]}
        if ok and want_cats:
            bad = []
            for it_res in res["items"]:
                w = want_cats.get(it_res["guid"])
                if w is None:
                    continue
                it_res["categories"] = _stored_categories(srv, _ro(), it_res["guid"])
                if it_res["categories"] != w:
                    bad.append(it_res["guid"])
            if bad:
                res["ok"] = False
                res["warning"] = ("Items were uploaded but the server did NOT store the requested categories on: "
                                  + ", ".join(bad) + ". They may be visible to everybody - fix or delete them now.")
        if not ok:
            res["hint"] = ("Upload failed. 401/403: login or missing 'add' permission / unknown category; "
                           "413: file larger than the server's max upload size; 400: bad payload. "
                           f"Server said: {srv.get_last_error()!s:.300}")
        return _out(res)
    except Exception as e:
        return _err(e)


@mcp.tool(name="adr_set_tags", annotations=WR)
def adr_set_tags(kind: str, guids: list[str], add: Optional[dict] = None, remove: Optional[list[str]] = None) -> str:
    """Add or remove tags on existing objects (kind: item | session | dataset | template).
    add = {name: value or null}; remove = [names]. Needs allow_write."""
    try:
        cfg = _cfg()
        _need(cfg, "allow_write", "Editing tags")
        srv = _server(cfg)
        done = []
        for g in guids:
            o = srv.get_object_from_guid(g, objtype=_cls(kind))
            if o is None:
                done.append({"guid": g, "error": "not found"})
                continue
            for r in remove or []:
                o.rem_tag(r)
            _apply_tags(o, add)
            code = srv.put_objects([o])
            done.append({"guid": g, "http_status": code, "tags": o.get_tags()})
        return _out({"results": done})
    except Exception as e:
        return _err(e)


@mcp.tool(name="adr_template_save", annotations=WR)
def adr_template_save(name: str = "", report_type: str = "Layout:basic", parent_guid: str = "", guid: str = "",
                      item_filter: Optional[str] = None, params: Optional[dict] = None,
                      html: Optional[str] = None, tags: Optional[dict] = None) -> str:
    """Create a report template, or update one when guid is given.

    report_type: Layout:basic | panel | box | tabs | carousel | slider | header | footer | iterator | tagprops |
      toc | reportlink | userdefined | pptx | pptxslide | datafilter, or Generator:tablemerge | tablereduce |
      tablerowcolumnfilter | tablevaluefilter | tablesortfilter | treemerge | sqlqueries | itemscomparison | statistical.
    parent_guid: empty for a new top-level report, else the template to nest under (appended as last child).
    item_filter: ADR query selecting the items this template shows (see adr_query).
    html: header HTML shown above the template's items (stored in params['HTML']).
    params: full params dict to merge (advanced; read an existing template with adr_get first).
    Needs allow_write. Returns the template GUID."""
    try:
        cfg = _cfg()
        _need(cfg, "allow_write", "Editing templates")
        srv = _server(cfg)
        ro = _ro()
        parent = srv.get_object_from_guid(parent_guid, objtype=ro.TemplateREST) if parent_guid else None
        if parent_guid and parent is None:
            return _out({"error": f"parent template {parent_guid} not found"})
        if guid:
            t = srv.get_object_from_guid(guid, objtype=ro.TemplateREST)
            if t is None:
                return _out({"error": f"template {guid} not found"})
            if name:
                t.name = name
        else:
            t = srv.create_template(name=name or "New Template", parent=parent, report_type=report_type)
        if item_filter is not None:
            t.set_filter(item_filter)
        if params:
            t.add_params(params)
        if html is not None:
            t.add_params({"HTML": html})
        _apply_tags(t, tags)
        to_put = [t] if (guid or parent is None) else [t, parent]
        code = srv.put_objects(to_put)
        return _out({"ok": code == 200, "http_status": code, "guid": str(t.guid), "name": t.name,
                     "report_type": t.report_type, "parent": parent_guid or None})
    except Exception as e:
        return _err(e)


@mcp.tool(name="adr_templates_json", annotations=WR)
def adr_templates_json(op: str, path: str, root_guid: str = "") -> str:
    """Export a whole report (template tree) to a JSON file, or import one - the way to copy report
    designs between servers and keep them under version control.
    op='export' needs root_guid and writes path (no overwrite). op='import' reads path and creates the
    templates on the server (needs allow_write)."""
    try:
        cfg = _cfg()
        srv = _server(cfg)
        if op == "export":
            p = settings.check_path(cfg, path, must_exist=False)
            if p.exists():
                return _out({"error": f"{p} exists. Choose a new file name."})
            p.parent.mkdir(parents=True, exist_ok=True)
            srv.store_json(root_guid, str(p))
            return _out({"saved": str(p), "bytes": p.stat().st_size})
        if op == "import":
            _need(cfg, "allow_write", "Importing templates")
            p = settings.check_path(cfg, path)
            srv.load_templates_from_file(str(p))
            return _out({"imported_from": str(p)})
        return _out({"error": "op must be 'export' or 'import'"})
    except Exception as e:
        return _err(e)


@mcp.tool(name="adr_report_export", annotations=WR)
def adr_report_export(template_guid: str, fmt: str, out_path: str, item_filter: str = "", signed_in: bool = False) -> str:
    """Export a rendered report to disk. fmt: 'html' (out_path = new folder; self-contained static site with
    index.html), 'pdf' or 'pptx' (out_path = new file; pptx only for pptx layouts).
    PDF uses the Ansys installation's renderer. Refuses to overwrite.
    The default HTML export fetches the pages ANONYMOUSLY: with ACLs on it holds only items that are in no category,
    i.e. visible to everybody. That is the export for the website - look at the result before it is used.
    signed_in=True (html only): fetch the pages as the configured login. The export then holds everything that login
    may see, confidential items included: INTERNAL use only, never for the website (tags such as visibility=public
    select items, they do not protect anything)."""
    try:
        cfg = _cfg()
        srv = _server(cfg)
        p = settings.check_path(cfg, out_path, must_exist=False)
        if p.exists():
            return _out({"error": f"{p} exists. Choose a new name."})
        flt = item_filter or None
        if fmt == "html":
            ver = str(cfg.get("ansys_version", "") or "")
            # One HTML export at a time; the client's exporter prints to stdout, which is the MCP channel.
            with _HTML_EXPORT_LOCK, contextlib.redirect_stdout(sys.stderr):
                if signed_in:
                    with _signed_in_session(cfg) as sess:
                        mod = _private_html_exporter(sess.s)
                        url = srv.build_url_with_query(template_guid, {"print": "html"}, flt)
                        if not ver:
                            ver = str(srv.get_api_version().get("ansys_version", "") or "")
                        p.mkdir(parents=True)
                        mod.ReportDownloadHTML(url=url, directory=str(p), filename="index.html",
                                               no_inline_files=False, ansys_version=ver).download()
                    idx = (p / "index.html").read_text(encoding="utf-8", errors="replace")
                    if _login_form(idx):
                        return _out({"error": f"The export in {p} contains the ADR login form (sign-in lost). "
                                              "Do not use it; delete the folder and try again."})
                else:
                    p.mkdir(parents=True)
                    srv.export_report_as_html(template_guid, str(p), item_filter=flt, ansys_version=ver)
            files = [f for f in p.rglob("*") if f.is_file()]
            return _out({"folder": str(p), "files": len(files), "bytes": sum(f.stat().st_size for f in files),
                         "index": str(p / "index.html"), "signed_in": bool(signed_in),
                         "use": "INTERNAL only" if signed_in else "anonymous view: website candidate, check it first"})
        if fmt not in ("pdf", "pptx"):
            return _out({"error": "fmt must be html, pdf or pptx"})
        if signed_in:
            return _out({"error": "signed_in is supported for fmt='html' only."})
        p.parent.mkdir(parents=True, exist_ok=True)
        if fmt == "pdf":
            srv.export_report_as_pdf(template_guid, str(p), item_filter=flt, delay=5000,
                                     exec_basis=str(Path(cfg["cei_bin"]).parent), ansys_version=str(cfg.get("ansys_version", "")))
        elif fmt == "pptx":
            srv.export_report_as_pptx(template_guid, str(p))
        else:
            return _out({"error": "fmt must be html, pdf or pptx"})
        if not p.exists():
            return _out({"error": f"Export produced no file. Last server error: {srv.get_last_error()!s:.300}"})
        return _out({"file": str(p), "bytes": p.stat().st_size})
    except Exception as e:
        return _err(e)


_HTML_EXPORT_LOCK = threading.Lock()  # one HTML export at a time (the exporter prints to stdout; see adr_report_export)


def _login_form(text: str) -> bool:
    """True when a page is the ADR (Django) login form."""
    return 'name="password"' in text and "csrfmiddlewaretoken" in text


class _signed_in_session:
    """Context manager giving a requests.Session signed in at <url>/login/ with the configured login. The password
    is never printed or put into a message. Raises RuntimeError when the sign-in does not take effect; logs out
    and closes the session on exit."""

    def __init__(self, cfg: dict):
        self.base = cfg["url"].rstrip("/")
        self._user, self._pw = cfg["username"], cfg["password"]
        self.s = None

    def _csrf(self, text: str) -> str:
        for c in self.s.cookies:
            if c.name == "csrftoken":
                return c.value
        m = (re.search(r'name="csrfmiddlewaretoken"[^>]*value="([^"]+)"', text)
             or re.search(r'value="([^"]+)"[^>]*name="csrfmiddlewaretoken"', text))
        return m.group(1) if m else ""

    def __enter__(self):
        import requests
        self.s = requests.Session()
        try:
            r = self.s.get(self.base + "/login/", timeout=60)
            tok = self._csrf(r.text)
            if not tok:
                raise RuntimeError("Sign-in failed: no CSRF token on the ADR login page.")
            r = self.s.post(self.base + "/login/", data={"username": self._user, "password": self._pw,
                                                         "csrfmiddlewaretoken": tok, "next": "/"},
                            headers={"Referer": self.base + "/login/"}, allow_redirects=False, timeout=60)
            if r.status_code == 403:
                raise RuntimeError("Sign-in failed: the ADR server rejected the CSRF token (HTTP 403).")
            loc = r.headers.get("Location", "")
            if r.status_code not in (301, 302, 303) or "/login" in loc:
                raise RuntimeError(f"Sign-in failed (HTTP {r.status_code}); check the login in the config file.")
            # Confirm that the session is kept: ADR pages greet a signed-in user ("Hello, <username>!",
            # website/templates/website/loginpartial.html in the 25.2 server).
            r = self.s.get(self.base + "/", timeout=60)
            if not re.search(r"Hello,\s*" + re.escape(self._user) + r"\s*!", r.text):
                raise RuntimeError("Sign-in did not take effect (session not kept); export stopped.")
            return self
        except BaseException:
            self.s.close()
            raise

    def __exit__(self, *exc):
        try:
            tok = self._csrf("")
            self.s.post(self.base + "/logout", data={"csrfmiddlewaretoken": tok},
                        headers={"Referer": self.base + "/"}, allow_redirects=False, timeout=30)
        except Exception:
            pass
        finally:
            self.s.close()
        return False


def _private_html_exporter(session):
    """A private copy of the client's report_download_html module whose 'requests' downloads through `session`.
    The shared module is never modified, so other exports (anonymous ones in particular) are unaffected."""
    import importlib.util
    import requests
    from ansys.dynamicreporting.core.utils import report_download_html as shared
    spec = importlib.util.spec_from_file_location("ansys.dynamicreporting.core.utils._rdh_signed", shared.__file__)
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "ansys.dynamicreporting.core.utils"
    spec.loader.exec_module(mod)

    class _Shim:  # stands in for the 'requests' module inside the private copy only
        codes = requests.codes

        @staticmethod
        def get(url, *a, **k):
            k.setdefault("timeout", 600)
            resp = session.get(url, *a, **k)
            if "/login" in urllib.parse.urlsplit(resp.url).path:
                raise RuntimeError("The ADR server sent the signed-in export to the login form (session lost); "
                                   "export stopped.")
            return resp

    mod.requests = _Shim
    return mod


_NO_GROUP_MSG = ("The ADR login is in no group. An ADR 25.2 server silently ignores category assignments from such a "
                 "login (even a superuser) and still answers 200, so the items would stay visible to everybody. "
                 "Put the login into a group first (adr_users ensure_user <login> groups=[...] or /admin/).")


def _stored_categories(srv, ro, guid):
    """Categories of an item as the SERVER has them (fresh read), or None when it cannot be read."""
    it = srv.get_object_from_guid(str(guid), objtype=ro.ItemREST)
    return None if it is None else sorted(it.categories)


@mcp.tool(name="adr_categories", annotations=WR)
def adr_categories(op: str = "list", name: str = "", owners: Optional[list[str]] = None,
                   viewers: Optional[list[str]] = None, changers: Optional[list[str]] = None,
                   deleters: Optional[list[str]] = None, item_guids: Optional[list[str]] = None) -> str:
    """Access control. A category carries the rights; an item is protected by the categories it is in.

    op='list': categories with their owner / viewer / changer / deleter GROUPS, plus the groups of the login.
    op='save': create category `name` or update it; each of owners/viewers/changers/deleters that is given
               REPLACES that list of group names (groups are made by an admin in /admin/).
    op='assign' / 'unassign': add or remove category `name` on the items in item_guids.
    The server must run with ACLs on (launcher option or --acls yes). Items in no category stay visible to
    everybody, including visitors who are not logged in. save/assign need allow_write."""
    try:
        cfg = _cfg()
        srv = _server(cfg)
        ro = _ro()
        if not srv.acls_enabled:
            return _out({"error": "ACLs are off on this server. Restart it with 'Enable per-item ACL support' (--acls yes)."})
        cats = {c.name: c for c in srv.get_objects(objtype=ro.ItemCategoryREST)}
        if op == "list":
            return _out({"my_groups": srv.get_user_groups(), "categories": [_summ(c, "category") for c in cats.values()]})
        _need(cfg, "allow_write", "Changing categories")
        if not name:
            return _out({"error": "name is required"})
        if op == "save":
            c = cats.get(name) or srv.create_item_category(name=name)
            for attr, val in (("owners", owners), ("viewers", viewers), ("changers", changers), ("deleters", deleters)):
                if val is not None:
                    setattr(c, attr, val)
            code = srv.put_objects([c])
            return _out({"ok": code == 200, "http_status": code, "category": _summ(c, "category")})
        if op in ("assign", "unassign"):
            if name not in cats:
                return _out({"error": f"category '{name}' does not exist; create it with op='save' first"})
            if not srv.get_user_groups():
                return _out({"error": _NO_GROUP_MSG})
            res = []
            for g in item_guids or []:
                it = srv.get_object_from_guid(g, objtype=ro.ItemREST)
                if it is None:
                    res.append({"guid": g, "error": "not found"})
                    continue
                (it.add_category if op == "assign" else it.remove_category)(name)
                code = srv.put_objects([it])
                stored = _stored_categories(srv, ro, g)
                want = (name in (stored or [])) == (op == "assign")
                r = {"guid": g, "http_status": code, "categories": stored, "ok": bool(code == 200 and stored is not None and want)}
                if not r["ok"]:
                    r["warning"] = "the server did not store the change (categories = what the server has now)"
                res.append(r)
            return _out({"ok": all(r.get("ok") for r in res), "results": res})
        return _out({"error": "op must be list, save, assign or unassign"})
    except Exception as e:
        return _err(e)


@mcp.tool(name="adr_delete", annotations=DEL)
def adr_delete(kind: str, guids: list[str], confirm: str = "") -> str:
    """Permanently delete objects (item | session | dataset | template | category). There is no undo.
    Deleting a session or dataset also deletes its items. Pass confirm='DELETE <n>' with n = number of guids.
    Needs "allow_delete": true in the config file. Ask the user before calling this."""
    try:
        cfg = _cfg()
        _need(cfg, "allow_delete", "Deleting")
        if confirm != f"DELETE {len(guids)}":
            return _out({"error": f"confirm must be exactly 'DELETE {len(guids)}'"})
        srv = _server(cfg)
        objs = [o for o in (srv.get_object_from_guid(g, objtype=_cls(kind)) for g in guids) if o is not None]
        code = srv.del_objects(objs) if objs else None
        return _out({"requested": len(guids), "found": len(objs), "http_status": code})
    except Exception as e:
        return _err(e)


@mcp.tool(name="adr_server", annotations=WR)
def adr_server(op: str = "status", db_directory: str = "", port: int = 0, acls: bool = True,
               hostname: str = "127.0.0.1", allow_remote_access: bool = False) -> str:
    """Look at or control a local ADR server through the Ansys launcher's command line.

    op='status' (default): reads nexus.conf / nexus.status of db_directory - port, pids, options. Read-only.
    op='create': make a new empty database in db_directory (must not exist yet).
    op='start': start a server on db_directory (port 0 = random; the real port appears in status).
    op='stop': stop the server running on db_directory.
    create/start/stop need "allow_server_control": true. Never stop a server the user started without asking."""
    try:
        cfg = _cfg()
        if not db_directory:
            return _out({"error": "db_directory is required (folder that holds db.sqlite3 and media/)"})
        d = settings.check_path(cfg, db_directory, must_exist=(op != "create"))
        if op == "status":
            out: dict = {"db_directory": str(d)}
            for fn in ("nexus.conf", "nexus.status"):
                f = d / fn
                if f.is_file():
                    txt = f.read_text(encoding="utf-8", errors="replace")
                    out[fn] = re.sub(r"(?im)^(.*(password|secret|key)\s*=).*$", r"\1 <hidden>", txt)[:3000]
            m = re.search(r"\[nginx\][^\[]*?port\s*=\s*(\d+)", out.get("nexus.status", ""), re.S)
            if m:
                out["url"] = f"http://{hostname}:{m.group(1)}"
                out["note"] = "nexus.status may be stale if the server crashed; confirm with adr_status."
            return _out(out)
        _need(cfg, "allow_server_control", "Server control")
        bat = Path(cfg["cei_bin"]) / f"adr_launcher{cfg.get('ansys_version', 252)}.bat"
        if not bat.is_file():
            return _out({"error": f"Launcher not found: {bat}. Set cei_bin / ansys_version in the config file."})
        if op == "create" and d.exists() and any(d.iterdir()):
            return _out({"error": f"{d} exists and is not empty"})
        if op not in ("create", "start", "stop"):
            return _out({"error": "op must be status, create, start or stop"})
        args = [str(bat), op, "--db_directory", str(d)]
        log = d.parent / f"adr_mcp_launcher_{d.name}.log"
        if op == "start":
            # The launcher stays in the foreground while the server runs, so it must be detached:
            # no pipes (a pipe held by the server would block this MCP process for ever), own process group.
            args += ["--server_port", str(port), "--server_hostname", hostname, "--acls", "yes" if acls else "no",
                     "--allow_remote_access", "yes" if allow_remote_access else "no", "--tray", "no"]
            import time
            t0 = time.time()
            flags = (0x00000008 | 0x00000200) if os.name == "nt" else 0  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
            with open(log, "ab") as lf:
                subprocess.Popen(args, stdout=lf, stderr=lf, stdin=subprocess.DEVNULL, creationflags=flags, close_fds=True)
            status, found = d / "nexus.status", None
            while time.time() - t0 < 60 and found is None:
                time.sleep(2)
                if status.is_file() and status.stat().st_mtime >= t0 - 1:
                    m = re.search(r"\[nginx\][^\[]*?port\s*=\s*(\d+)", status.read_text(errors="replace"), re.S)
                    found = m.group(1) if m else None
            if found is None:
                return _out({"started": False, "command": " ".join(args), "hint": f"no port in nexus.status after 60 s; read {log} and {d / 'nexus.log'}"})
            return _out({"started": True, "url": f"http://{hostname}:{found}", "command": " ".join(args), "launcher_log": str(log),
                         "next": "the config file's url decides which server the other tools talk to; ask the user before changing it"})
        with open(log, "ab") as lf:
            r = subprocess.run(args, stdout=lf, stderr=lf, stdin=subprocess.DEVNULL, timeout=90)
        return _out({"command": " ".join(args), "returncode": r.returncode, "launcher_log": str(log)})
    except subprocess.TimeoutExpired:
        return _out({"error": "launcher did not return within 90 s; check adr_server op=status"})
    except Exception as e:
        return _err(e)


_DJANGO_ADMIN_SCRIPT = r"""
import json
from django.contrib.auth.models import User, Group, Permission
a = json.load(open(ARGS_FILE, encoding="utf-8"))
MODELS = ("session", "dataset", "item", "template", "itemcategory", "itemcategoryrelation")
out = {"changed": []}
if a["op"] == "ensure_group":
    g, created = Group.objects.get_or_create(name=a["name"])
    # ADR checks an item through its categories and lets a GLOBAL view/change/delete/own permission on the model
    # itemcategory override the per-category rights (ceireports/acls.py check_perm, accept_global_perms). So only the
    # role 'manager' gets those; 'editor' and 'viewer' see a categorised item only through rights on its category.
    DATA = ("session", "dataset", "item", "template")
    if a["role"] == "manager":
        codes = [x + "_" + m for x in ("add", "change", "delete", "view") for m in MODELS]
    elif a["role"] == "editor":
        codes = [x + "_" + m for x in ("add", "change", "delete", "view") for m in DATA] + ["add_itemcategory"]
    else:
        codes = ["view_" + m for m in DATA]
    g.permissions.set(Permission.objects.filter(content_type__app_label__in=["data", "reports"], codename__in=codes))
    out["changed"].append(("created group " if created else "updated group ") + g.name)
elif a["op"] == "ensure_user":
    u, created = User.objects.get_or_create(username=a["name"])
    if created:
        u.set_unusable_password(); u.is_staff = False; u.is_superuser = False; u.save()
    for gn in a.get("groups") or []:
        u.groups.add(Group.objects.get(name=gn))
    out["changed"].append(("created user " if created else "updated user ") + u.username)
out["groups"] = [{"name": g.name, "permissions": sorted(g.permissions.values_list("codename", flat=True))} for g in Group.objects.all()]
out["users"] = [{"username": u.username, "superuser": u.is_superuser, "staff": u.is_staff, "active": u.is_active,
                 "password_set": u.has_usable_password(), "groups": sorted(u.groups.values_list("name", flat=True))}
                for u in User.objects.all()]
print("ADRJSON" + json.dumps(out))
"""


@mcp.tool(name="adr_users", annotations=WR)
def adr_users(db_directory: str, op: str = "list", name: str = "", role: str = "viewer",
              groups: Optional[list[str]] = None) -> str:
    """Users and groups of a LOCAL (sqlite) ADR database, through the Ansys installation's own Django tools.

    op='list': users (never passwords; only whether one is set) and groups with their model permissions.
    op='ensure_group': create group `name` or reset its permissions. role='viewer' = view sessions, datasets, items,
        templates; role='editor' = add/change/delete/view on those + may create categories. Both reach a categorised
        item ONLY through rights on its category (adr_categories). role='manager' = editor + global rights on all
        categories, i.e. sees and edits everything whatever the category - give it to very few people.
    op='ensure_user': create user `name` WITHOUT a password (the user or an admin sets it in /admin/), not staff,
        not superuser, and add it to `groups`.
    Rights on individual categories are then given with adr_categories. db_directory is the folder with
    db.sqlite3. ensure_* need "allow_server_control": true. Does not work for PostgreSQL servers."""
    try:
        import tempfile
        cfg = _cfg()
        d = settings.check_path(cfg, db_directory)
        if not (d / "db.sqlite3").is_file():
            return _out({"error": f"no db.sqlite3 in {d}"})
        if op not in ("list", "ensure_group", "ensure_user"):
            return _out({"error": "op must be list, ensure_group or ensure_user"})
        if op != "list":
            _need(cfg, "allow_server_control", "Changing users and groups")
            if not re.fullmatch(r"[A-Za-z0-9_.\-]{2,60}", name or ""):
                return _out({"error": "name: 2-60 letters, digits, _ . -"})
            if role not in ("manager", "editor", "viewer"):
                return _out({"error": "role must be manager, editor or viewer"})
        cei = Path(cfg["cei_bin"])
        ver = cfg.get("ansys_version", 252)
        py, dj = cei / f"cpython{ver}.bat", cei.parent / f"nexus{ver}" / "django"
        if not py.is_file() or not (dj / "manage.py").is_file():
            return _out({"error": f"Ansys Python or ADR code not found ({py}, {dj}). Check cei_bin / ansys_version."})
        tmp = Path(tempfile.mkdtemp(prefix="adr_mcp_"))
        (tmp / "args.json").write_text(json.dumps({"op": op, "name": name, "role": role, "groups": groups or []}), encoding="utf-8")
        (tmp / "job.py").write_text("ARGS_FILE = r'%s'\n" % (tmp / "args.json") + _DJANGO_ADMIN_SCRIPT, encoding="utf-8")
        env = dict(os.environ, CEI_NEXUS_LOCAL_DB_DIR=str(d), CEI_NEXUS_LOCAL_MEDIA_DIR=str(d),
                   CEI_NEXUS_ENABLE_ACLS="1", DJANGO_SETTINGS_MODULE="ceireports.settings")
        code = "exec(open(r'%s', encoding='utf-8').read())" % (tmp / "job.py")
        with open(tmp / "out.txt", "wb") as lf:
            r = subprocess.run([str(py), str(dj / "manage.py"), "shell", "-c", code], cwd=str(dj), env=env,
                               stdout=lf, stderr=lf, stdin=subprocess.DEVNULL, timeout=150)
        txt = (tmp / "out.txt").read_text(encoding="utf-8", errors="replace")
        m = re.search(r"ADRJSON(\{.*\})", txt)
        if not m:
            return _out({"error": "Django command gave no result", "returncode": r.returncode, "output_tail": txt[-1500:]})
        return _out(json.loads(m.group(1)))
    except subprocess.TimeoutExpired:
        return _out({"error": "Django command did not finish within 150 s"})
    except Exception as e:
        return _err(e)


def main() -> None:
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    mcp.run()


if __name__ == "__main__":
    main()

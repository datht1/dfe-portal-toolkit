"""Health check:  python -m adr_mcp.selftest [--live]
Without --live: imports, tool list, config file. With --live: also logs in and runs read-only calls."""
import asyncio
import json
import sys

from . import server, settings


def main() -> int:
    fails = 0
    cfg = settings.load()
    print("config file:", cfg["_config_file"], "(found)" if cfg["_config_found"] else "(MISSING - copy adr_mcp_config.example.json)")
    print("url:", cfg["url"], "| user set:", bool(cfg["username"]), "| password set:", bool(cfg["password"]),
          "| write:", cfg["allow_write"], "| delete:", cfg["allow_delete"], "| server control:", cfg["allow_server_control"])

    async def tools():
        return [t.name for t in await server.mcp.list_tools()]

    names = asyncio.run(tools())
    print(len(names), "tools:", ", ".join(names))
    if len(names) < 16:
        fails += 1
    try:
        import ansys.dynamicreporting.core as adr
        print("ansys-dynamicreporting-core", getattr(adr, "__version__", "?"))
    except Exception as e:
        print("FAIL import ansys.dynamicreporting.core:", e)
        fails += 1
    if "--live" in sys.argv:
        st = json.loads(server.adr_status())
        print("status ok:", st.get("ok"), "|", st.get("server") or st.get("problem"))
        if not st.get("ok"):
            fails += 1
        else:
            print("counts:", st.get("counts"))
            q = json.loads(server.adr_query("item", "A|i_type|cont|scene;", 3))
            print("scene items:", q.get("total"), [o["name"] for o in q.get("objects", [])])
            t = json.loads(server.adr_templates_tree())
            print("reports:", [r["name"] for r in t.get("reports", [])][:15])
    print("SELFTEST", "FAILED" if fails else "OK")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

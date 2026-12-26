"""Terminal interface. All research operations use the same contracts as MCP."""
import argparse
import json
import os
import sys
from importlib.metadata import version

from . import local
from .dataset import ROOT, Problem, verified
from .models import CATEGORIES, DIMENSIONS
from .query import execute


def parser():
    p = argparse.ArgumentParser(prog="personas", description="Research NVIDIA synthetic Malaysian personas locally.")
    p.add_argument("--json", action="store_true", help="Machine-readable JSON")
    subs = p.add_subparsers(dest="command", required=True)

    def command(name, help_text):
        child = subs.add_parser(name, help=help_text, description=help_text)
        child.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        return child

    def fields(child):
        child.add_argument("--fields", type=lambda v: v.split(","), help="Comma-separated columns or excerpt. UUID always included.")

    def filters(child):
        group = child.add_argument_group("Filters", "Repeat a category for OR. Different fields use AND.")
        for name in CATEGORIES:
            group.add_argument("--" + name.replace("_", "-"), action="append")
        group.add_argument("--age-min", type=int)
        group.add_argument("--age-max", type=int)
        group.add_argument("--keyword", help="Literal Malay narrative substring")

    for name, help_text in [("info", "Source and revision"), ("schema", "Verified field names and types"),
                            ("verify", "Offline hashes, schema, records and UUIDs"),
                            ("doctor", "Check local dependencies, dataset and executables offline")]:
        command(name, help_text)
    command("update", "Compare upstream metadata without installing changes").add_argument(
        "--check", required=True, action="store_true")
    command("service", "Manage only the Malaysia Personas tunnel").add_argument(
        "action", choices=["status", "restart", "logs"])
    f = command("filters", "List filters or page through the values of one field")
    f.add_argument("--field", choices=CATEGORIES)
    f.add_argument("--prefix")
    f.add_argument("--offset", type=int, default=0)
    f.add_argument("--limit", type=int, default=50)
    g = command("get", "Read one UUID")
    g.add_argument("uuid")
    g.add_argument("--full", action="store_true")
    fields(g)
    s = command("stats", "Population counts and percentages within the synthetic dataset")
    s.add_argument("--dimension", choices=DIMENSIONS, default="state")
    filters(s)
    c = command("compare", "Compare two groups specified as JSON filter objects")
    c.add_argument("--group-a", type=json.loads, required=True)
    c.add_argument("--group-b", type=json.loads, required=True)
    c.add_argument("--dimension", choices=DIMENSIONS, default="education_level")
    for name, desc in [("search", "Search in UUID order"), ("sample", "Sample without replacement"),
                       ("panel", "Create a panel, optionally save it locally"),
                       ("export", "Save a local JSON or CSV sample to exports/")]:
        sub = command(name, desc)
        filters(sub)
        fields(sub)
        sub.add_argument("--count", type=int, default=10, help="1–50, default 10")
        if name == "search":
            sub.add_argument("--offset", type=int, default=0)
            continue
        sub.add_argument("--seed", type=int)
        group = sub.add_mutually_exclusive_group()
        group.add_argument("--method", choices=["random", "stratified", "diverse"], default="random")
        for method in ("diverse", "stratified"):
            group.add_argument("--" + method, dest="method", action="store_const", const=method)
        sub.add_argument("--by", choices=DIMENSIONS)
        sub.add_argument("--secondary", choices=DIMENSIONS)
        if name == "panel":
            sub.add_argument("--save", metavar="SLUG", help="Save ordered IDs and criteria privately")
            sub.add_argument("--expose", action="store_true", help="Make this saved panel available to MCP clients")
        if name == "export":
            sub.add_argument("--format", choices=["json", "csv"], default="json")
    panels = command("panels", "List, read, explicitly expose, hide or remove your saved panels")
    panels.add_argument("action", nargs="?", default="list", choices=["list", "show", "expose", "hide", "remove"])
    panels.add_argument("name", nargs="?")
    panels.add_argument("--offset", type=int, default=0)
    fields(panels)
    return p


def dispatch(cmd, args):
    if cmd == "schema":
        return verified()[0]["schema"]
    if cmd == "verify":
        manifest, _ = verified(full=True)
        return {"ok": True, "integrity": "SHA-256, schema, counts and UUIDs passed", **manifest}
    if cmd == "doctor":
        data = execute("dataset_info", {})
        return {"root": str(ROOT), "python": sys.version.split()[0], "duckdb": version("duckdb"),
                "mcp": version("mcp"), "executable": os.access(ROOT / ".venv/bin/personas-mcp", os.X_OK),
                "records": data["records"], "revision": data["revision"], "network_checked": False}
    if cmd == "service":
        from .service import service
        return service(args["action"])
    if cmd == "update":
        from .acquire import remote
        manifest, _ = verified()
        rev, files = remote()
        return {"installed": manifest["revision"], "upstream": rev, "new_revision": rev != manifest["revision"],
                "data_changed": any(f["upstream_sha256"] != old["upstream_sha256"] or f["bytes"] != old["bytes"]
                                    for f, old in zip(files, manifest["files"])), "applied": False}
    if cmd == "panels":
        action = args.pop("action")
        name = args.get("name")
        if action == "list":
            if name or args.get("fields"):
                raise Problem("Use panels show NAME to retrieve a panel.")
            return execute("list_panels", {"offset": args["offset"]}, local=True)
        if not name or args.pop("offset"):
            raise Problem("Supply one panel name without pagination.")
        if action == "show":
            return execute("get_panel", args, local=True)
        if args.get("fields"):
            raise Problem("Use --fields with show only.")
        return local.manage(action, name)
    tool = {"info": "dataset_info", "filters": "list_filters", "sample": "sample_personas",
            "panel": "create_panel", "export": "sample_personas", "get": "get_persona",
            "stats": "get_statistics", "search": "search_personas", "compare": "compare_groups"}[cmd]
    if cmd in ("sample", "search", "panel", "export", "stats"):
        args["filters"] = {k: args.pop(k) for k in (*CATEGORIES, "age_min", "age_max", "keyword") if k in args}
    name = args.pop("save", None)
    exposed = args.pop("expose", False)
    if exposed and not name:
        raise Problem("Use --expose with --save NAME.")
    fmt = args.pop("format", None)
    result = execute(tool, args, local=True)
    if fmt:
        return local.export(result, fmt)
    if name:
        if not result["ids"]:
            raise Problem("Cannot save an empty panel.")
        local.save_panel(name, result, exposed)
        result.update(saved=name, exposed=exposed)
    return result


def human(result, indent=0):
    prefix = " " * indent
    for key, value in result.items():
        label = key.replace("_", " ")
        if isinstance(value, dict):
            print(f"{prefix}{label}")
            human(value, indent + 2)
        elif isinstance(value, list) and value and isinstance(value[0], dict):
            print(f"{prefix}{label} ({len(value)})")
            for row in value:
                if "uuid" in row:
                    print(prefix + "  " + row["uuid"])
                    human({k: v for k, v in row.items() if k != "uuid"}, indent + 4)
                else:
                    print(prefix + "  " + "  ·  ".join(f"{k} {v}" for k, v in row.items()))
        elif value is not None and key != "ids":
            if isinstance(value, (list, tuple)):
                value = ", ".join(map(str, value))
            print(f"{prefix}{label:<18} {value}")


def main():
    os.umask(0o077)
    args = {k: v for k, v in vars(parser().parse_args()).items() if v is not None}
    machine = args.pop("json")
    cmd = args.pop("command")
    try:
        data = dispatch(cmd, args)
        if machine:
            print(json.dumps(data, ensure_ascii=False))
        else:
            human(data)
    except (Problem, FileExistsError, OSError, ValueError) as exc:
        if isinstance(exc, Problem):
            message = str(exc)
        elif isinstance(exc, FileExistsError):
            message = "Destination already exists. Choose a new name."
        else:
            message = f"Operation failed ({type(exc).__name__}). Check permissions, network or dataset."
        print(json.dumps({"error": message}) if machine else message, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()

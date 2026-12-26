"""Run the seven real cases and save bounded evidence privately outside version control."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import tempfile

from mcp import Client, StdioServerParameters

from malaysia_personas.dataset import ROOT
from malaysia_personas.query import execute


async def main():
    os.umask(0o077)
    out = ROOT / ".runtime"
    out.mkdir(exist_ok=True, mode=0o700)
    info = execute("dataset_info", {})
    fields = ["uuid", "state", "district", "age", "labour_status"]
    form = {"seed": 42, "count": 10, "fields": fields}
    workers = execute("create_panel", {**form, "method": "stratified", "by": "state",
                      "filters": {"state": ["Selangor", "Kuala Lumpur"], "age_min": 30, "age_max": 45,
                                  "labour_status": "employed"}})
    assert workers["quotas"] == {"WP Kuala Lumpur": 5, "Selangor": 5}
    assert all(p["labour_status"] == "Bekerja" and 30 <= p["age"] <= 45 for p in workers["profiles"])
    east = execute("create_panel", {**form, "method": "diverse", "filters": {"state": ["Sabah", "Sarawak"]}})
    assert east["quotas"] == {"Sabah": 5, "Sarawak": 5} and east["distinct_pairs"] == 10
    panel_args = dict(seed=42, count=20, fields=["uuid"])
    panel = execute("create_panel", panel_args)
    cli = json.loads(subprocess.check_output([str(ROOT / ".venv/bin/personas"), "panel", "--json", "--count", "20",
                                              "--seed", "42", "--fields", "uuid"], cwd=tempfile.gettempdir()))
    assert len(set(panel["ids"])) == 20 and cli["ids"] == panel["ids"]
    compare = execute("compare_groups", {"group_a": {"state": "Sabah"}, "group_b": {"state": "Sarawak"}})
    assert compare["overlap"] == 0
    full = execute("get_persona", {"uuid": panel["ids"][0], "full": True})
    assert len(full["profile"]) == 25
    review = execute("create_panel", {"seed": 42, "count": 4, "method": "diverse"})
    for mode in ["auto", "legacy"]:
        async with Client(StdioServerParameters(command=str(ROOT / ".venv/bin/personas-mcp")), mode=mode) as client:
            result = await client.call_tool("create_panel", panel_args)
            assert result.structured_content["ids"] == panel["ids"]
            print("Ordered UUIDs match after restart", client.protocol_version)
    evidence = {"source": info, "transformations": "Selected rows. Malay excerpts are the first 180 characters. "
                "Computed distributions and illustrative simulation are separate from original NVIDIA data.",
                "1_data": {"stats": execute("get_statistics", {}), "filters": execute("list_filters", {})},
                "2_workers": workers, "3_districts": east, "4_seed_42": panel, "5_education": compare,
                "6_full_record": full, "7_usability": review,
                "illustrative_exercise": {
                    "material": "Illustrative checkout copy created for this test: Shipping fee shown after payment.",
                    "observation": "The text says shipping cost will be shown after payment. No website was visited.",
                    "simulation": "A shopper might hesitate without the total. This is an AI hypothesis.",
                    "recommendation": "Show postcode-based shipping and the full total before payment.",
                    "unknown": "How real customers would respond, how often, and whether any live site has this issue."}}
    file = out / "acceptance.json"
    if file.is_symlink():
        raise RuntimeError("Unexpected path.")
    file.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
    print("Seven cases passed. Private evidence", file)
    for item in (workers, east):
        print(item["quotas"], item.get("distinct_pairs"))
    for a, b in zip(compare["group_a"]["distribution"], compare["group_b"]["distribution"]):
        print(a["value"], a["count"], a["percent"], b["count"], b["percent"])


if __name__ == "__main__":
    asyncio.run(main())

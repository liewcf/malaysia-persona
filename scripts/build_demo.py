"""Build the offline demo sample from the verified local release, without network access."""
import json
from collections import Counter

from malaysia_personas.dataset import ROOT, connect, verified

REVISION = "79a50e90c576493ad8fd406636a85b6696ef1979"


def main():
    doc, paths = verified(full=True)
    if doc["revision"] != REVISION:
        raise SystemExit("Review the dataset revision before rebuilding the demo.")
    # There is no name column. Only use profiles with a short, name-like introduction.
    name_pattern = r"^([A-Z][a-zA-Z]+(?: (?:[A-Z][a-zA-Z]+|bin|binti|anak)){1,5}) (?:ialah|merupakan) "
    with connect(paths) as db:
        result = db.execute("""
            SELECT uuid, state, district, age, sex, labour_status AS status,
                   regexp_extract(persona, ?, 1) AS name, persona AS story
            FROM people
            WHERE name <> ''
            QUALIFY row_number() OVER (PARTITION BY state ORDER BY sha256('42:' || uuid), uuid) <= 100
            ORDER BY sha256('42:' || uuid), uuid
        """, [name_pattern])
        keys = [column[0] for column in result.description]
        rows = [dict(zip(keys, row)) for row in result.fetchall()]
    counts = Counter(row["state"] for row in rows)
    if len(counts) != 16 or set(counts.values()) != {100}:
        raise SystemExit("Expected 100 profiles per state or territory.")
    payload = dict(revision=REVISION, profiles=rows)
    target = ROOT / "demo" / "sample.js"
    target.write_text("const sample = " + json.dumps(payload, ensure_ascii=False) + ";\n", encoding="utf-8")
    print(f"Prepared {len(rows)} synthetic profiles.")


if __name__ == "__main__":
    main()

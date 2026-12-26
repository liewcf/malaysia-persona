"""All identifiers and expressions below come from the schema allowlists."""
from collections import Counter
import secrets
import threading
import time

import duckdb

from . import panels
from .dataset import Problem, connect, verified
from .models import CATEGORIES, COLUMNS, COMPACT, DIMENSIONS, NARRATIVES, validate

ALIASES = {
    "state": {"kl": "WP Kuala Lumpur", "kuala lumpur": "WP Kuala Lumpur",
              "labuan": "WP Labuan", "putrajaya": "WP Putrajaya",
              "penang": "Pulau Pinang", "malacca": "Melaka"},
    "labour_status": {"working": "Bekerja", "employed": "Bekerja", "unemployed": "Penganggur",
                      "outside labour force": "Luar Tenaga Buruh", "outside labor force": "Luar Tenaga Buruh"},
    "sex": {"male": "Lelaki", "female": "Perempuan"},
    "marital_status": {"married": "Berkahwin", "never married": "Belum pernah berkahwin",
                       "widowed": "Balu/Duda", "divorced": "Bercerai"},
    "education_level": {
        "no formal education": "Tiada Pendidikan Formal", "primary": "Sekolah Rendah",
        "lower secondary": "Menengah Rendah", "upper secondary": "Menengah Atas",
        "pre-university": "Pra Universiti",
        "specialised technical certificate": "Program Sijil Kemahiran Khusus dan Teknikal",
        "certificate or diploma": "Tertiari (Sijil/Diploma)",
        "degree or advanced diploma and above": "Tertiari (Ijazah/Diploma Lanjutan dan Ke Atas)",
    },
    "occupation": {
        "managers": "Pengurus", "professionals": "Profesional", "armed forces": "Anggota angkatan tentera",
        "technicians and associate professionals": "Juruteknik dan profesional bersekutu",
        "clerical support": "Pekerja sokongan perkeranian", "service and sales": "Pekerja perkhidmatan dan jualan",
        "skilled agriculture forestry and fisheries": "Pekerja kemahiran pertanian, perhutanan, penternakan, dan perikanan",
        "craft and related trades": "Pekerja kemahiran dan pekerja pertukangan yang berkaitan",
        "machine operators and assemblers": "Operator mesin dan loji, dan pemasang",
        "elementary occupations": "Pekerjaan asas",
        "retired/homemaker/no job/student": "Pesara/Suri Rumah/Tiada pekerjaan/Pelajar",
    },
    "region": {"central": "Wilayah Tengah", "northern": "Wilayah Utara", "southern": "Wilayah Selatan",
               "east coast": "Wilayah Pantai Timur", "sabah region": "Wilayah Sabah",
               "sarawak region": "Wilayah Sarawak"},
}
AGE_BAND = "printf('%d-%d', (age // 10)*10, (age // 10)*10 + 9)"
METHOD_VERSION = "sha256-v1"
SLOT = threading.Lock()


def dimension(name):
    if name not in DIMENSIONS:
        raise Problem("Unsupported dimension.")
    return AGE_BAND if name == "age_band" else name


class Query:
    def __init__(self, db, doc, local):
        self.db, self.doc, self.local = db, doc, local
        self.revision = doc["revision"]
        self.cache = {}

    def values(self, key):
        if key not in CATEGORIES:
            raise Problem("Unsupported filter. See list_filters.")
        if key not in self.cache:
            self.cache[key] = [r[0] for r in self.db.execute(
                f"SELECT DISTINCT {key} FROM people WHERE {key} IS NOT NULL ORDER BY 1").fetchall()]
        return self.cache[key]

    def filters(self, req):
        if req.field:
            values = self.values(req.field)
            if req.prefix:
                values = [v for v in values if v.casefold().startswith(req.prefix.casefold())]
            end = req.offset + req.limit
            return dict(field=req.field, values=values[req.offset:end], total=len(values),
                        next_offset=end if end < len(values) else None,
                        aliases=ALIASES.get(req.field, {}))
        if req.prefix or req.offset:
            raise Problem("Choose a field for prefix or pagination.")
        return dict(age_min=20, age_max=95, dimensions=DIMENSIONS, fields=COLUMNS + ("excerpt",),
                    categories={k: self.values(k) if k not in ("city", "district", "postcode")
                                else {"count": len(self.values(k)), "paged": True} for k in CATEGORIES},
                    aliases=ALIASES, keyword="Literal substring in original Malay narratives",
                    logic="OR within each list, AND across fields, inclusive age bounds.")

    def where(self, filters):
        raw = filters.model_dump(exclude_none=True)
        if raw.get("age_min", 0) > raw.get("age_max", 120):
            raise Problem("age_min exceeds age_max.")
        clauses, params, canonical = [], [], {}
        for key, val in raw.items():
            if key in ("age_min", "age_max"):
                clauses.append("age >= ?" if key == "age_min" else "age <= ?")
                params.append(val)
                canonical[key] = val
            elif key == "keyword":
                clauses.append("(" + " OR ".join(f"contains(lower({n}), lower(?))" for n in NARRATIVES) + ")")
                params.extend([val] * len(NARRATIVES))
                canonical[key] = val
            else:
                values = {x.casefold(): x for x in self.values(key)}
                terms = [val] if isinstance(val, str) else val
                try:
                    selected = sorted({values[ALIASES.get(key, {}).get(t.casefold(), t).casefold()] for t in terms})
                except KeyError:
                    raise Problem(f"Unsupported {key} value. See list_filters(field='{key}').") from None
                canonical[key] = selected
                clauses.append(f"{key} IN (SELECT unnest(?))")
                params.append(selected)
        return " AND ".join(clauses) or "TRUE", params, canonical

    def profiles(self, ids, fields):
        if len(ids) != len(set(ids)):
            raise Problem("Duplicate IDs in panel.")
        if not ids:
            return []
        keys = list(dict.fromkeys(["uuid", *(fields or COMPACT)]))
        cols = ["left(persona, 180) AS excerpt" if k == "excerpt" else k for k in keys]
        result = self.db.execute(
            f"SELECT {','.join(cols)} FROM people WHERE uuid IN (SELECT unnest(?))", [ids]).fetchall()
        rows = {row[0]: dict(zip(keys, row)) for row in result}
        if len(rows) != len(ids):
            raise Problem("At least one UUID is absent from this revision.")
        return [rows[key] for key in ids]

    def search(self, req):
        clause, args, canonical = self.where(req.filters)
        ids = [r[0] for r in self.db.execute(
            f"SELECT uuid FROM people WHERE {clause} ORDER BY uuid LIMIT ? OFFSET ?",
            [*args, req.count + 1, req.offset]).fetchall()]
        return dict(filters=canonical, profiles=self.profiles(ids[:req.count], req.fields),
                    next_offset=req.offset + req.count if len(ids) > req.count else None)

    def sample(self, req, panel=False):
        clause, args, canonical = self.where(req.filters)
        seed = secrets.randbits(53) if req.seed is None else req.seed
        selection = dict(filters=canonical, seed=seed, count=req.count, method=req.method)
        primary, secondary = "'all'", "'all'"
        order = "score, uuid"
        rank = ""
        if req.method == "random" and req.by or req.method != "diverse" and req.secondary:
            raise Problem("by requires stratified or diverse. secondary requires diverse.")
        if req.method != "random":
            by = req.by or "state"
            primary = dimension(by)
            selection["by"] = by
            inner = "score, uuid"
            if req.method == "diverse":
                other = req.secondary or ("district" if by == "state" else "state")
                if other == by:
                    raise Problem("Choose different primary and secondary dimensions.")
                secondary = dimension(other)
                selection["secondary"] = other
                rank = ", covered AS (SELECT *, row_number() OVER (PARTITION BY grp, subgrp ORDER BY score, uuid) AS turn FROM eligible)"
                inner = "turn, score, uuid"
            source = "covered" if rank else "eligible"
            rank += f", balanced AS (SELECT *, row_number() OVER (PARTITION BY grp ORDER BY {inner}) AS slot FROM {source})"
            order = "slot, sha256(? || CAST(grp AS VARCHAR)), grp, uuid"
        sql = f"""WITH eligible AS (
            SELECT uuid, {primary} AS grp, {secondary} AS subgrp, sha256(? || uuid) AS score
            FROM people WHERE {clause}) {rank}
            SELECT uuid, grp, subgrp FROM {'balanced' if rank else 'eligible'}
            ORDER BY {order} LIMIT ?"""
        prefix = f"{seed}:"
        rows = self.db.execute(sql, [prefix, *args, *([prefix] if rank else []), req.count]).fetchall()
        ids = [r[0] for r in rows]
        result = dict(selection=selection, method_version=METHOD_VERSION, actual=len(ids),
                      shortfall=req.count - len(ids), profiles=self.profiles(ids, req.fields))
        if panel:
            result["ids"] = ids
        if rank:
            result["allocation"] = "Equal rounds across available groups, skipping exhausted groups."
            result["quotas"] = dict(Counter(str(r[1]) for r in rows))
            if req.method == "diverse":
                result["distinct_pairs"] = len({r[1:] for r in rows})
        return result

    def panel(self, req):
        if req.name and (req.ids or req.revision):
            raise Problem("Use a name alone or IDs with a revision.")
        if req.name in panels.PRESETS:
            title, params = panels.PRESETS[req.name]
            sample = validate("create_panel", {"seed": 42, "fields": req.fields, **params})
            return dict(self.sample(sample, panel=True), name=req.name, description=title, kind="recipe")
        if req.name:
            saved = panels.read(req.name, self.local)
            ids, revision = saved["ids"], saved["revision"]
        else:
            ids, revision = req.ids, req.revision
        if not ids or not revision:
            raise Problem("Supply an approved name or nonempty IDs and revision.")
        if revision != self.revision:
            raise Problem("Dataset revision mismatch. Regenerate the panel explicitly via CLI.")
        result = dict(ids=ids, profiles=self.profiles(ids, req.fields), kind="fixed")
        if req.name:
            result.update(name=req.name, method_version=saved["method_version"])
            if self.local:
                result["selection"] = saved["selection"]
        return result

    def distribution(self, filters, key):
        clause, args, canonical = self.where(filters)
        pairs = self.db.execute(
            f"SELECT {dimension(key)}, count(*) FROM people WHERE {clause} GROUP BY 1 ORDER BY 1", args).fetchall()
        counts = dict(pairs)
        total = sum(counts.values())
        missing = counts.pop(None, 0)
        if key in CATEGORIES:
            values = self.values(key)
        else:
            values = [r[0] for r in self.db.execute(f"SELECT DISTINCT {dimension(key)} FROM people ORDER BY 1").fetchall()]
        distribution = [{"value": value, "count": counts.get(value, 0),
                         "percent": round(counts.get(value, 0) * 100 / total, 3) if total else None}
                        for value in values]
        return dict(filters=canonical, denominator=total, missing=missing, distribution=distribution)

    def run(self, tool, req):
        match tool:
            case "dataset_info":
                return dict(source=self.doc["source"], licence=self.doc["licence"],
                            attribution=self.doc["attribution"], records=self.doc["rows"],
                            verified_at=self.doc["verified_at"], synthetic=True, age_range=[20, 95],
                            narratives_per_record=6, language="Malay", dataset_unit="one UUID")
            case "list_filters":
                return self.filters(req)
            case "search_personas":
                return self.search(req)
            case "get_persona":
                if req.full and req.fields:
                    raise Problem("Use full or fields, not both.")
                return {"profile": self.profiles([req.uuid], COLUMNS if req.full else req.fields)[0]}
            case "sample_personas" | "create_panel":
                return self.sample(req, panel=tool == "create_panel")
            case "get_panel":
                return self.panel(req)
            case "list_panels":
                return panels.catalog(req, self.local)
            case "get_statistics":
                return dict(dimension=req.dimension, **self.distribution(req.filters, req.dimension))
            case "compare_groups":
                a, left, _ = self.where(req.group_a)
                b, right, _ = self.where(req.group_b)
                overlap = self.db.execute(f"SELECT count(*) FROM people WHERE ({a}) AND ({b})", left + right).fetchone()[0]
                return dict(dimension=req.dimension, overlap=overlap,
                            group_a=self.distribution(req.group_a, req.dimension),
                            group_b=self.distribution(req.group_b, req.dimension))
        raise Problem("Unknown tool.")


def execute(tool, arguments, *, local=False, timeout=15.0, cancelled=None):
    req = validate(tool, arguments)
    deadline = time.monotonic() + timeout
    if not SLOT.acquire(timeout=min(2.0, timeout)):
        raise Problem("Busy. Retry shortly.")
    try:
        doc, paths = verified()
        if set(doc["schema"]) != set(COLUMNS):
            raise Problem("Unsupported schema. Review the release before querying.")
        with connect(paths) as db:
            done = threading.Event()

            def expired():
                return time.monotonic() >= deadline or (cancelled is not None and cancelled.is_set())

            def watchdog():
                while not done.wait(0.025):
                    if expired():
                        db.interrupt()

            timer = threading.Thread(target=watchdog, daemon=True)
            timer.start()
            try:
                if not expired():
                    result = Query(db, doc, local).run(tool, req)
                    if not expired():
                        return {"revision": doc["revision"], **result}
                raise Problem("Query timed out or was cancelled.")
            except duckdb.Error as exc:
                if expired():
                    raise Problem("Query timed out or was cancelled.") from None
                raise Problem("Database query failed. Check integrity or narrow the request.") from exc
            finally:
                done.set()
                timer.join()
    finally:
        SLOT.release()

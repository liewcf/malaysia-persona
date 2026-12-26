from hashlib import sha256
import runpy
import unittest

from malaysia_personas.dataset import ROOT


helper = runpy.run_path(ROOT / "skills/malaysia-personas/scripts/panel_reuse.py")
checked_ids, Evidence = helper["checked_ids"], helper["Evidence"]
REV = "a" * 40
IDS = [f"{i:032x}" for i in range(510)]


def response(request, **values):
    return dict(revision=REV, ids=request["ids"], profiles=[dict(uuid=uid, **values) for uid in request["ids"]])


class PanelReuseTests(unittest.TestCase):
    def test_truncated_reordered_or_duplicate_membership(self):
        digest = sha256("\n".join(IDS).encode()).hexdigest()
        group = dict(count=510, ids=IDS, ordered_ids_sha256=digest)
        self.assertEqual(checked_ids(group), IDS)
        for ids in (IDS[:-1], IDS[::-1], [IDS[0], *IDS[:-1]], [*IDS[:-1], "abcd"]):
            with self.assertRaises(ValueError):
                checked_ids({**group, "ids": ids})

    def test_only_missing_original_fields_then_zero(self):
        evidence = Evidence(REV)
        self.assertEqual(evidence.missing(IDS, ["uuid"]), [])
        batches = evidence.missing(IDS[:500], ["state", "occupation"])
        self.assertEqual([len(b["ids"]) for b in batches], [25] * 20)
        for req in batches:
            evidence.remember(req, response(req, state="Selangor", occupation="Profesional"))
        req, = evidence.missing(IDS, ["state"])
        evidence.remember(req, response(req, state="Selangor"))
        req, = evidence.missing(IDS + IDS[500:], ["state", "occupation"])
        self.assertEqual(req, dict(revision=REV, ids=IDS[500:], fields=["occupation"]))
        evidence.remember(req, response(req, occupation=None))
        self.assertEqual(evidence.missing(IDS, ["occupation", "state"]), [])
        self.assertEqual(len(evidence.rows), 510)

    def test_mixed_gaps_and_aggregate_only_handoff(self):
        evidence = Evidence(REV)
        group = dict(ids=IDS, summary=dict(fields_examined=["age"], denominator=510))
        ids = checked_ids(group)
        self.assertEqual(len(evidence.missing(ids, ["age"])), 21)
        req, = evidence.missing(ids[:2], ["age"])
        evidence.remember(req, response(req, age=39))
        self.assertEqual(evidence.missing(ids[:4], ["state", "age", "age"]), [
            dict(revision=REV, ids=ids[:2], fields=["state"]),
            dict(revision=REV, ids=ids[2:4], fields=["age", "state"])])

    def test_reject_entire_invalid_batch(self):
        evidence = Evidence(REV)
        req, = evidence.missing(IDS[:2], ["state"])
        good = response(req, state="Selangor")
        for patch in (dict(revision="b" * 40), dict(ids=IDS[1:3]),
                      dict(profiles=good["profiles"][::-1]), dict(profiles=[good["profiles"][0]]),
                      dict(profiles=[good["profiles"][0], dict(uuid=IDS[1])])):
            with self.assertRaises(ValueError):
                evidence.remember(req, {**good, **patch})
            self.assertEqual(evidence.rows, {})
        with self.assertRaises(ValueError):
            evidence.remember({**req, "revision": "b" * 40}, good)
        evidence.remember(req, good)
        conflict = response(req, state="Selangor", age=35)
        conflict["profiles"][1]["state"] = "Sabah"
        with self.assertRaises(ValueError):
            evidence.remember(req, conflict)
        self.assertEqual(evidence.rows[IDS[0]], good["profiles"][0])

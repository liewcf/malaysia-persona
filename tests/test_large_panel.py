import unittest

from malaysia_personas.query import execute
from scripts.test_codex import check_large_panel, collect_ids


class LargePanelTests(unittest.TestCase):
    def test_500_replay_and_early_stop(self):
        draws, batches = [], []

        def call(tool, args):
            if tool == "create_panel":
                self.assertEqual(args["fields"], ["uuid"])
                if args["method"] == "random":
                    draws.append((args["seed"], args["count"]))
            if tool == "get_panel":
                batches.append(args["ids"])
            return execute(tool, args)

        result = check_large_panel(call)
        ids = result["ids"]
        self.assertEqual(len(set(ids)), 500)
        self.assertTrue(set(ids).isdisjoint(result["excluded_ids"]))
        self.assertEqual(draws, [(seed, 50) for seed in range(42, 52)] + [(52, 15)])
        self.assertEqual((result["repeats_removed"], result["excluded_hits"]), (5, 10))
        self.assertEqual([len(b) for b in batches], [25] * 20)
        self.assertEqual([uid for batch in batches for uid in batch], ids)

    def test_search_stops_at_target_or_null_offset(self):
        revision = execute("dataset_info", {})["revision"]
        filters = dict(state="WP Kuala Lumpur", age_min=45, age_max=45, labour_status="Bekerja")
        pages = []

        def call(tool, args):
            self.assertEqual(tool, "search_personas")
            self.assertEqual(args["fields"], ["uuid"])
            pages.append((args["offset"], args["count"]))
            return execute(tool, args)

        ids, _, _ = collect_ids(call, revision, filters, 65)
        self.assertEqual(pages, [(0, 50), (50, 15)])
        pages.clear()
        all_ids, _, _ = collect_ids(call, revision, filters, 200)
        self.assertEqual(pages, [(0, 50), (50, 50), (100, 50)])
        self.assertEqual(len(set(all_ids)), 125)
        self.assertEqual(ids, all_ids[:65])

    def test_shortfall_and_changed_revision(self):
        def search(tool, args):
            return dict(revision="v1", profiles=[{"uuid": "a"}, {"uuid": "a"}], next_offset=0)

        self.assertEqual(collect_ids(search, "v1", {}, 5), (["a"], 1, 0))
        with self.assertRaises(AssertionError):
            collect_ids(search, "v2", {}, 5)

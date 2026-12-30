"""Exercise the commands as suggested to readers, without executing example network requests."""
import argparse
from contextlib import redirect_stderr
import io
from pathlib import Path
import runpy
import shlex
import sys
import unittest
from unittest.mock import patch

from tests.specialization_support import ROOT, read_json, script


FIND = script("research-director","find_actions")


class Parsed(Exception):
    """Stop as soon as the actual argument parser accepts the invocation."""


class CatalogExamples(unittest.TestCase):
    def test_each_example_is_accepted_by_its_real_script_parser(self):
        parse = argparse.ArgumentParser.parse_args
        def accept(parser, *args, **kwargs):
            parse(parser, *args, **kwargs)
            raise Parsed
        for action in FIND.catalog():
            with self.subTest(command=action["key"]):
                path = Path(action["path"])
                errors = io.StringIO()
                with (patch.object(sys,"argv",[str(path),*shlex.split(action["example"])]),
                      patch.object(sys,"path",[str(path.parent),*sys.path]),
                      patch.object(argparse.ArgumentParser,"parse_args",accept), redirect_stderr(errors)):
                    try:
                        runpy.run_path(str(path), run_name="__main__")
                    except Parsed:
                        continue
                    except SystemExit:
                        self.fail(errors.getvalue())
                    self.fail("expected an argparse parser; review this example separately")

    def test_public_queries_are_returned_and_visible_without_all_flag(self):
        for name in ("action-discovery-v1.json","action-discovery-v1.3-transfer.json"):
            data = read_json(ROOT/"evals/fixtures"/name)
            for row in data["queries"]:
                with self.subTest(query=row["query"]):
                    result = FIND.find(row["query"])
                    shown = [a["key"] for a in result["actions"] if a["suggested"] and a["available"]][:3]
                    self.assertTrue(shown)
                    self.assertEqual(shown[0],row["expected"])

    def test_catalog_includes_at_least_one_exercised_query_for_each_skill(self):
        by_key = {a["key"]:a["skill"] for a in FIND.catalog()}
        q = read_json(ROOT/"evals/fixtures/action-discovery-v1.3-transfer.json")["queries"]
        self.assertEqual(set(by_key.values()), {by_key[row["expected"]] for row in q})


if __name__ == "__main__":
    unittest.main()

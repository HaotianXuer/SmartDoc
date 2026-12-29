#!/usr/bin/env python3
"""Guards for the multi-level table header repair.

The dangerous failure is not "repair did nothing" - that leaves the old
behaviour - but "repair invented a group", which would relabel real data
columns. These tests pin the trigger condition and the skip conditions, and
check the corpus actually carries the recovered names.
"""
import unittest
from pathlib import Path

import docpack

CORPUS = Path("/home/user/agent/DSH/workspace/paperweave-trial")

TOTAL_LOSS = (
    '<table><tr><td colspan="4"></td><td colspan="5"></td></tr>'
    '<tr><td>Tracker</td><td>HOTA</td><td>MOTA</td><td>AssA</td><td>IDs</td>'
    '<td>Frag</td><td>HOTA</td><td>MOTA</td><td>AssA</td><td>IDs</td>'
    '<td>Frag</td></tr>'
    '<tr><td>A</td><td>1</td><td>2</td><td>3</td><td>4</td><td>5</td>'
    '<td>6</td><td>7</td><td>8</td><td>9</td><td>10</td></tr></table>')
ROW_LABEL_SPAN = (
    '<table><tr><td colspan="3"></td><td colspan="5">MOT17</td>'
    '<td colspan="5">MOT20</td></tr>'
    '<tr><td>NMS</td><td>act</td><td>lost</td><td>HOTA</td><td>MOTA</td>'
    '<td>IDF1</td><td>DetA</td><td>AssA</td><td>HOTA</td><td>MOTA</td>'
    '<td>IDF1</td><td>DetA</td><td>AssA</td></tr>'
    '<tr><td>0.8</td><td>3</td><td>rate</td><td>68.09</td><td>80.08</td>'
    '<td>85.15</td><td>66.15</td><td>70.53</td><td>68.03</td><td>85.75</td>'
    '<td>89.12</td><td>67.41</td><td>68.85</td></tr></table>')
FULL_HEADER = (
    '<table><tr><td colspan="3">MOT17</td><td colspan="3">MOT20</td></tr>'
    '<tr><td>HOTA</td><td>MOTA</td><td>IDF1</td>'
    '<td>HOTA</td><td>MOTA</td><td>IDF1</td></tr>'
    '<tr><td>1</td><td>2</td><td>3</td><td>4</td><td>5</td><td>6</td></tr></table>')


if CORPUS.exists():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "fix_group_headers",
        Path(__file__).resolve().parent / "tools" / "fix_group_headers.py")
    fx = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fx)
else:  # pragma: no cover - corpus absent
    fx = None


@unittest.skipIf(fx is None, "corpus not present")
class RepairTrigger(unittest.TestCase):
    def test_total_loss_is_repaired(self):
        self.assertTrue(fx.needs_repair(TOTAL_LOSS))

    def test_row_label_span_is_repaired(self):
        # Three blank columns that are row labels, then real group names.
        self.assertTrue(fx.needs_repair(ROW_LABEL_SPAN))

    def test_intact_header_is_left_alone(self):
        self.assertFalse(fx.needs_repair(FULL_HEADER))

    def test_flat_table_is_left_alone(self):
        flat = ('<table><tr><td>A</td><td>B</td></tr>'
                '<tr><td>1</td><td>2</td></tr></table>')
        self.assertFalse(fx.needs_repair(flat))


@unittest.skipIf(fx is None, "corpus not present")
class GroupAssignment(unittest.TestCase):
    def test_group_is_chosen_by_label_centre(self):
        # Two groups centred at 250 and 500; columns at 100..550.
        centres = [100, 200, 300, 400, 500, 550]
        groups = [(250.0, "Car"), (500.0, "Pedestrian")]
        flags = [False, True, True, True, True, True]
        out = fx._group_for(centres, groups, flags)
        self.assertIsNone(out[0])
        self.assertEqual(out[1], "Car")
        self.assertEqual(out[2], "Car")
        self.assertEqual(out[3], "Pedestrian")
        self.assertEqual(out[-1], "Pedestrian")


@unittest.skipIf(fx is None, "corpus not present")
class CorpusIsRepaired(unittest.TestCase):
    def test_oc_sort_table4_columns_are_qualified(self):
        blocks = {b.block_id: b for b in docpack.load_corpus(CORPUS)}
        header, body = docpack.table_to_rows(
            blocks["blk_585df53aa1224584cf30"].text)
        self.assertIn("Car HOTA↑", header)
        self.assertIn("Pedestrian HOTA↑", header)
        # Row data must not have moved: car OC-SORT HOTA is 74.64.
        car = header.index("Car HOTA↑")
        row = next(r for r in body if r[0] == "OC-SORT")
        self.assertEqual(row[car], "74.64")

    def test_survey_table_groups_are_qualified(self):
        blocks = {b.block_id: b for b in docpack.load_corpus(CORPUS)}
        text = blocks.get("blk_c58b68cd45ed1b3f930b")
        if text is None:
            self.skipTest("survey table not in corpus")
        header, _ = docpack.table_to_rows(text.text)
        self.assertIn("MOT17 HOTA↑", header)
        self.assertIn("MOT20 HOTA↑", header)


if __name__ == "__main__":
    unittest.main()

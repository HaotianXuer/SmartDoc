#!/usr/bin/env python3
"""Offline tests for the chart-reading rules (no VLM, no network).

These lock the three failure modes that a full run exposed, because each of
them silently produced a *wrong* number rather than no number:

1. a frame montage read as a plot (59 points on a 42-pixel lattice)
2. a guessed ramp instead of a read curve (0.01, 0.02, ... 0.11)
3. a label-repair pass that echoes the prompt's placeholder ("名字")

The verdict (`assess`) is pure, so these tests exercise the real decision path
the pipeline uses, not a re-implementation.
"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))

import chart_read


SCATTER = {
    "caption": "",
    "description": ("The figure is a scatter plot comparing MOTA and IDF1 of "
                    "trackers on MOT20. The x-axis represents IDF1, ranging "
                    "from 71.0 to 78.5, y-axis MOTA from 72.5 to 79.0."),
}

MONTAGE = {
    "caption": "Figure 5. Visualization results of ByteTrack.",
    "description": ("The figure displays six sequences from the MOT17 "
                    "validation set. Each sequence includes multiple frames."),
}


class PlotGate(unittest.TestCase):
    def test_scatter_with_axis_ranges_is_a_plot(self):
        self.assertTrue(chart_read.looks_like_plot(SCATTER["description"],
                                                   SCATTER["caption"]))

    def test_frame_montage_is_not_a_plot(self):
        # "visualization results" + "each frame" is the tell; the captioner
        # writes exactly this for a montage of tracked frames.
        self.assertFalse(chart_read.looks_like_plot(MONTAGE["description"],
                                                    MONTAGE["caption"]))

    def test_architecture_diagram_is_not_a_plot(self):
        desc = ("The figure illustrates the pipeline of the tracker: a detector "
                "feeds a Kalman filter and a matching stage.")
        self.assertFalse(chart_read.looks_like_plot(desc, ""))


class Parsing(unittest.TestCase):
    def test_parenthesised_and_xy_forms_both_parse(self):
        got = chart_read.parse("ByteTrack: (30, 80)\nFairMOT: x=25, y=73.5")
        self.assertEqual([(p["name"], p["x"], p["y"]) for p in got],
                         [("ByteTrack", 30.0, 80.0), ("FairMOT", 25.0, 73.5)])

    def test_unreadable_rows_are_dropped_not_zeroed(self):
        got = chart_read.parse("ByteTrack: (30, 80)\nX: 无法读取\n")
        self.assertEqual(len(got), 1)


class HallucinationGuards(unittest.TestCase):
    def test_lattice_points_are_rejected(self):
        # 3 x-values, constant 168-pixel step: a layout grid, not data.
        points = [{"name": f"p{i}", "x": x, "y": y}
                  for i, (x, y) in enumerate([(0, 168), (168, 168), (336, 168),
                                              (0, 336), (168, 336), (336, 336)])]
        self.assertIn("lattice", chart_read.suspicious(points) or "")

    def test_uniform_ramp_is_rejected(self):
        points = [{"name": "U", "x": 5.0 * i, "y": 0.01 * (i + 1)}
                  for i in range(10)]
        self.assertIn("ramp", chart_read.suspicious(points) or "")

    def test_real_scatter_passes(self):
        points = [{"name": n, "x": x, "y": y} for n, x, y in
                  (("MAA", 71.0, 74.0), ("ReMOT", 73.0, 77.5),
                   ("ByteTrack", 75.0, 78.0), ("BoT-SORT", 76.0, 77.5),
                   ("OCSORT", 76.5, 76.0), ("StrongSORT++", 77.0, 73.5),
                   ("BoT-SORT-ReID", 78.0, 78.0))]
        self.assertIsNone(chart_read.suspicious(points))

    def test_points_outside_the_stated_axis_range_are_dropped(self):
        # The description says y starts at 72.5; a dot at y=0 was invented.
        points = [{"name": "MAA", "x": 71.0, "y": 74.0},
                  {"name": "ByteTrack", "x": 75.0, "y": 0.0},
                  {"name": "BoT-SORT", "x": 76.0, "y": 77.5},
                  {"name": "OCSORT", "x": 76.5, "y": 76.0},
                  {"name": "ReMOT", "x": 73.0, "y": 77.5}]
        verdict = chart_read.assess(points, SCATTER)
        kept = {p["name"] for p in verdict["indexed"]}
        self.assertIn("MAA", kept)
        self.assertNotIn("ByteTrack", kept)
        self.assertTrue(verdict["outside_axis"])

    def test_single_panel_point_counts_are_low_confidence(self):
        points = [{"name": "ByteTrack", "x": 30.0, "y": 80.0},
                  {"name": "FairMOT", "x": 25.0, "y": 74.0}]
        self.assertEqual(chart_read.assess(points, SCATTER)["indexed"], [])

    def test_duplicate_labels_from_two_panels_are_not_indexed(self):
        points = [{"name": n, "x": x, "y": y} for n, x, y in
                  (("ByteTrack", 55.0, 60.0), ("ByteTrack", 75.0, 78.0),
                   ("FairMOT", 60.0, 65.0), ("FairMOT", 70.0, 72.0),
                   ("OCSORT", 65.0, 68.0), ("OCSORT", 72.0, 74.0))]
        self.assertEqual(chart_read.assess(points, SCATTER)["indexed"], [])


class PackIntegration(unittest.TestCase):
    """The reading must change what the pack can answer, not just sit in a file.

    These assert on `blk_23576...` (the MOT20 scatter) rather than the MOT17
    one: the latter is rejected by the table cross-check, and that rejection is
    itself the behaviour worth locking. A test written against the rejected
    figure would demand the pipeline keep a reading that contradicts its own
    paper.
    """

    CORPUS = Path("/home/user/agent/DSH/workspace/corpus-wide")
    GOOD = "blk_23576f0261c30d235ca9"
    REJECTED = "blk_c0a6eda9117cfc88800c"

    def setUp(self):
        if not (self.CORPUS / "chart_text.jsonl").exists():
            self.skipTest("corpus-wide chart readings not built")

    def test_verified_reading_reaches_the_block_text(self):
        import docpack
        blocks = {b.block_id: b for b in docpack.load_corpus(self.CORPUS)}
        block = blocks.get(self.GOOD)
        self.assertIsNotNone(block)
        self.assertIn("[chart]", block.text)
        self.assertIn("ByteTrack≈(75, 78)", block.text)
        self.assertTrue(block.asset)
        self.assertIn("[image:", docpack.PackItem(block, "figure-anchor", 0.0).render())

    def test_contradicted_reading_is_not_indexed(self):
        import docpack
        blocks = {b.block_id: b for b in docpack.load_corpus(self.CORPUS)}
        block = blocks.get(self.REJECTED)
        self.assertIsNotNone(block)
        self.assertNotIn("[chart]", block.text)

    def test_question_with_a_legend_label_pins_the_chart(self):
        import docpack
        pack = docpack.build_pack(
            self.CORPUS, "散点图里 ByteTrack 的 IDF1 和 MOTA 各是多少？", 5000,
            docpack.Counter(), docs=["doc_4d6c8cdf0ee444dc"])
        pinned = [i for i in pack.items if i.reason == "figure-anchor"]
        self.assertTrue(pinned, "chart block with a matching legend label must be pinned")
        self.assertIn("[chart]", pinned[0].block.text)


class TableCrossCheck(unittest.TestCase):
    """`verify_chart_read` must reject a fabricated ladder and accept a real read."""

    def setUp(self):
        import docpack
        self.docpack = docpack
        self.blocks = docpack.load_corpus(Path(
            "/home/user/agent/DSH/workspace/corpus-wide"))

    def test_contradicting_points_are_rejected(self):
        import sys as _sys
        _sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
        import verify_chart_read as v
        # The MOT20 ladder the 7B actually produced: labels are real, values
        # advance by exactly 2.0, and FairMOT sits at 61.8 / 67.3 in the paper.
        points = [{"name": n, "x": x, "y": y} for n, x, y in
                  (("TransCenter", 58.0, 50.0), ("FairMOT", 68.0, 67.0),
                   ("SNDT", 70.0, 69.0), ("ByteTrack", 78.0, 75.0))]
        got = v.judge(points, self.blocks, "doc_4d6c8cdf0ee444dc")
        self.assertEqual(got["verdict"], "rejected")

    def test_true_reading_verifies(self):
        import sys as _sys
        _sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
        import verify_chart_read as v
        points = [{"name": n, "x": x, "y": y} for n, x, y in
                  (("MAA", 71.0, 74.0), ("ByteTrack", 75.0, 78.0),
                   ("OCSORT", 76.5, 76.0), ("StrongSORT++", 77.0, 73.5))]
        got = v.judge(points, self.blocks, "doc_4d6c8cdf0ee444dc")
        self.assertEqual(got["verdict"], "verified")


class ParserRegressions(unittest.TestCase):
    """Each case is a reply the 7B actually produced and our regex dropped."""

    def setUp(self):
        import sys as _sys
        _sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
        import chart_read
        self.cr = chart_read

    def test_parentheses_in_a_legend_name_do_not_drop_the_row(self):
        # SED legends are `Leptonic,kT(1+z)=100 keV` and `NaI (n0)`. A name
        # group that forbade brackets discarded 12 rows on one figure, and the
        # empty result was then reported as "the model could not read".
        got = self.cr.parse("Leptonic,kT(1+z)=100 keV: (10^4, 10^3)\n"
                            "NaI (n0): (10^2, 10^-5)")
        self.assertEqual([p["name"] for p in got],
                         ["Leptonic,kT(1+z)=100 keV", "NaI (n0)"])
        self.assertEqual(got[0]["x"], 10000.0)

    def test_echoed_label_prefix_is_not_a_name(self):
        got = self.cr.parse("label: TransCenter: (58, 50)")
        self.assertEqual(got, [{"name": "TransCenter", "x": 58.0, "y": 50.0}])

    def test_power_notation_keeps_its_exponent(self):
        got = self.cr.parse("BB+PL: (10^2, 10^-5)")
        self.assertEqual(got[0]["x"], 100.0)
        self.assertEqual(got[0]["y"], 1e-05)

    def test_latex_axis_limits_are_read(self):
        # `ranging from \(10^4\) to \(10^7\)` produced no range at all, so
        # the axis check silently did nothing on every spectrum figure.
        got = self.cr.axis_ranges(
            r"x-axis represents energy in keV, ranging from \(10^4\) to \(10^7\).")
        self.assertEqual(got[0], (1e4, 1e7))


class VerifyRegressions(unittest.TestCase):
    """The judge must not pass a reading the paper's own table contradicts."""

    def setUp(self):
        import sys as _sys
        _sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
        import docpack, verify_chart_read
        self.v = verify_chart_read
        self.blocks = docpack.load_corpus(Path(
            "/home/user/agent/DSH/workspace/corpus-wide"))

    def test_log_axis_value_is_not_matched_by_absolute_tolerance(self):
        # 3e-7 vs the table's 0.64 differ by 0.64, which is inside 1.5. Both
        # axes matching different rows is what a real reading looks like, so
        # only the ratio guard stops this.
        self.assertFalse(self.v.close(3e-07, 0.64))
        self.assertTrue(self.v.close(78.0, 77.8))

    def test_x_and_y_must_come_from_two_cells_of_one_row(self):
        # `(78, 78)` cannot borrow IDF1=78.4 and IDF1=81.5 from the same row.
        got = self.v.judge([{"name": "BoT-SORT-ReID", "x": 78.0, "y": 78.0}],
                           self.blocks, "doc_4d6c8cdf0ee444dc")
        self.assertEqual(got["verdict"], "verified")
        got = self.v.judge([{"name": "MAA", "x": 74.0, "y": 74.0}],
                           self.blocks, "doc_4d6c8cdf0ee444dc")
        self.assertEqual(got["verdict"], "rejected")


if __name__ == "__main__":
    unittest.main()

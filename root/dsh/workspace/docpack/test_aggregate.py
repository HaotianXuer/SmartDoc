#!/usr/bin/env python3
"""Regression tests for the table-index aggregator (max/min over tables).

Each case is a measured defect from the six-paper corpus, kept because the
failure mode is a *confident wrong number* rather than a miss.
"""
import unittest
from pathlib import Path

import aggregate

CORPUS = Path("/home/user/agent/DSH/workspace/corpus-wide")


@unittest.skipUnless((CORPUS / "indexes" / "search.sqlite3").exists(),
                     "wide corpus not present")
class AggregateScoping(unittest.TestCase):
    def ask(self, question):
        return aggregate.evaluate(CORPUS, question)

    def test_multi_dataset_caption_does_not_shift_columns(self):
        # CenterTrack Table 4 is captioned "Ablation study on MOT17, KITTI, and
        # nuScenes" but its columns are labelled "KITTI MOTA↑" / "nuScenes ...".
        # Reading the caption as the table's scope let a MOT17 question accept a
        # KITTI column and answered 88.7 (KITTI Car MOTA).
        agg = self.ask("三篇论文里 MOT17 上最高的 MOTA 是多少？")
        self.assertNotEqual(agg.answer, "88.7")
        if agg.winner:
            self.assertNotIn("KITTI", agg.winner.column.upper())

    def test_mot20_max_is_the_bot_sort_reid_row(self):
        agg = self.ask("六篇论文里 MOT20 上最高的 HOTA 是多少？")
        self.assertEqual(agg.answer, "63.3")
        self.assertIn("BoT-SORT", agg.winner.row + agg.winner.table)

    def test_ranking_without_superlative_refuses(self):
        agg = self.ask("MOT20 上 HOTA 是多少？")
        self.assertIsNone(agg.answer)
        self.assertIn("no superlative", agg.reason)

    def test_group_header_table_reports_which_group(self):
        # StrongSORT TABLE VII splits into "Car ..." and "Pedestrian ..."
        # columns. The answer must carry the group, or 77.75 looks like a
        # KITTI-wide HOTA rather than a Car-only value.
        agg = self.ask("六篇论文里，KITTI 上报告的最高 HOTA 是多少？")
        self.assertEqual(agg.answer, "77.75")
        self.assertIn("Car", agg.winner.column)


@unittest.skipUnless((CORPUS / "indexes" / "search.sqlite3").exists(),
                     "wide corpus not present")
class SuperlativePackAnchor(unittest.TestCase):
    """A max question's winning table must survive packing.

    Measured defect (fixed): "六篇论文里，MOT20 测试集上报告的最高 HOTA" built an
    8K pack that contained BoT-SORT Table 3 (MOT17) but not Table 4 (MOT20,
    63.3). The model read the MOT17 table and answered 65.0 - the MOT17 value -
    with full confidence, three runs in a row. Retrieval cannot separate the two
    tables (same paper, same wording, same columns), so the pack now carries the
    aggregator's winner as an anchor.
    """

    @classmethod
    def setUpClass(cls):
        import docpack
        cls.docpack = docpack
        cls.counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)

    def test_winning_table_is_anchored(self):
        question = "六篇论文里，MOT20 测试集上报告的最高 HOTA 是多少？出自哪篇论文、哪个 tracker？"
        pack = self.docpack.build_pack(CORPUS, question, 8000, self.counter)
        anchors = [i.block for i in pack.items if i.reason == "aggregate-anchor"]
        self.assertEqual(len(anchors), 1, [i.reason for i in pack.items])
        self.assertEqual(anchors[0].block_id, "blk_8f770940a1e4a23c34ca")
        self.assertIn("63.3", anchors[0].text)
        self.assertIn("63.3", pack.notes.get("aggregate", ""))

    def test_anchor_answers_the_question_without_a_model(self):
        # The note is the deterministic answer; the table is its evidence.
        pack = self.docpack.build_pack(
            CORPUS, "六篇论文里，MOT20 测试集上报告的最高 HOTA 是多少？",
            8000, self.counter)
        self.assertIn("= 63.3", pack.notes["aggregate"])
        self.assertIn("BoT-SORT-ReID", pack.notes["aggregate"])

    def test_plain_question_gets_no_anchor(self):
        pack = self.docpack.build_pack(
            CORPUS, "ByteTrack 在 MOT20 测试集上的 HOTA、MOTA、IDF1 分别是多少？",
            8000, self.counter)
        self.assertFalse([i for i in pack.items if i.reason == "aggregate-anchor"])
        self.assertNotIn("aggregate", pack.notes)

    def test_doc_scoped_pack_anchors_that_document_only(self):
        # A fan-out worker must report *its* paper's value; the judge compares.
        # Scoping to StrongSORT must not anchor BoT-SORT's corpus-maximum table.
        pack = self.docpack.build_pack(
            CORPUS, "六篇论文里，MOT20 测试集上报告的最高 HOTA 是多少？",
            5000, self.counter, docs=["doc_70de892392301f90"])
        anchors = [i.block for i in pack.items if i.reason == "aggregate-anchor"]
        self.assertEqual([b.document_id for b in anchors], ["doc_70de892392301f90"])
        self.assertIn("= 62.6", pack.notes["aggregate"])


if __name__ == "__main__":
    unittest.main()

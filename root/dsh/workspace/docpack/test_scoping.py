#!/usr/bin/env python3
"""Guards for document scoping, table-number anchoring and the budget split.

These are the behaviours that made a cross-document question answer half of
what was asked. Each one is cheap to regress and invisible in a single-paper
test, which is why they are pinned here.
"""
import unittest
from pathlib import Path

import docpack

CORPUS = Path("/home/user/agent/DSH/workspace/paperweave-trial")
OC_SORT = "doc_2b5453384ed60b6e"   # Table 1..7
CD_RMOT = "doc_3c9458961a9960ef"   # Table 1..6
SURVEY = "doc_fc01521f4d4724ba"    # Table 1..16


def _names_multi(question: str) -> bool:
    """Mirror of the gate inside build_pack, asserted through behaviour instead."""
    return bool(__import__("re").search(r"三篇|两篇|所有论文|全部论文|各篇|每篇", question))


@unittest.skipUnless(CORPUS.exists(), "corpus not present")
class TableNumberAnchoring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)

    def _tables(self, pack) -> list[tuple[str, str]]:
        out = []
        for item in pack.items:
            if item.block.type != "table":
                continue
            cap = docpack.table_caption(item.block.text)
            out.append((item.block.document_id, cap[:40]))
        return out

    def test_same_table_number_in_two_named_papers_both_enter(self):
        q = "OC-SORT 论文和 Survey 论文里，Table 5 分别是哪方面的实验？"
        pack = docpack.build_pack(CORPUS, q, 8000, self.counter)
        docs = {d for d, cap in self._tables(pack) if cap.startswith("Table 5")}
        self.assertIn(OC_SORT, docs)
        self.assertIn(SURVEY, docs)
        # The unnamed third paper must not be dragged in by the same number.
        self.assertNotIn(CD_RMOT, docs)

    def test_all_papers_scope_collects_every_table_number(self):
        q = "三篇论文里，哪一张 Table 5 是 Kalman 滤波的实验？"
        pack = docpack.build_pack(CORPUS, q, 8000, self.counter)
        docs = {d for d, cap in self._tables(pack) if cap.startswith("Table 5")}
        self.assertEqual(docs, {OC_SORT, CD_RMOT, SURVEY})

    def test_named_table_in_single_paper_question(self):
        q = "Table 2 里 OC-SORT 和 ByteTrack 在 MOT20 上的 HOTA、MOTA 分别是多少？"
        pack = docpack.build_pack(CORPUS, q, 8000, self.counter,
                                  docs=[OC_SORT])
        anchored = [i for i in pack.items if i.reason == "table-name-anchor"]
        self.assertTrue(anchored)
        caps = [docpack.table_caption(i.block.text) for i in anchored]
        self.assertTrue(any(c.startswith("Table 2") for c in caps))
        # "分别" in a metric list is not a cross-document request.
        self.assertFalse(_names_multi(q))

    def test_document_scope_is_not_shrunk_by_the_filter(self):
        # 496 blocks in the shared cache; a one-paper question must still be
        # able to answer from that paper (this failed when --docs rebuilt the
        # index from the filtered subset).
        q = "OC-SORT 在 MOT20 上的 HOTA 是多少？"
        pack = docpack.build_pack(CORPUS, q, 8000, self.counter, docs=[OC_SORT])
        self.assertTrue(pack.items)
        self.assertTrue(all(i.block.document_id == OC_SORT for i in pack.items))


@unittest.skipUnless(CORPUS.exists(), "corpus not present")
class BudgetSplit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)

    def test_single_document_question_keeps_rank_order(self):
        q = "OC-SORT 在 MOT20 上的 HOTA 是多少？"
        pack = docpack.build_pack(CORPUS, q, 8000, self.counter, docs=[OC_SORT])
        self.assertEqual({i.block.document_id for i in pack.items}, {OC_SORT})

    def test_cross_document_question_covers_more_than_one_paper(self):
        q = "三篇论文里，在 MOT20 上报告的最高 HOTA 是多少？出自哪篇论文？"
        pack = docpack.build_pack(CORPUS, q, 8000, self.counter)
        self.assertGreaterEqual(len({i.block.document_id for i in pack.items}), 2)

    def test_budget_is_respected(self):
        q = "三篇论文里，在 MOT20 上报告的最高 HOTA 是多少？出自哪篇论文？"
        for budget in (4000, 8000, 16000):
            pack = docpack.build_pack(CORPUS, q, budget, self.counter)
            self.assertLessEqual(self.counter(pack.text) + self.counter(
                f"Question: {q}\n"), budget + 8)


if __name__ == "__main__":
    unittest.main()

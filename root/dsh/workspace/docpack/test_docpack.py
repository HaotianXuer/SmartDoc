#!/usr/bin/env python3
"""Offline regression tests for the docpack prototype.

Run: /home/user/miniconda3/envs/dev/bin/python -m unittest -v test_docpack
"""

from pathlib import Path
import unittest

import docpack

CORPUS = Path("/home/user/agent/DSH/workspace/paperweave-trial")
SURVEY = "doc_fc01521f4d4724ba"
Q_MOT20 = "OC-SORT 和 ByteTrack 在 MOT20 上的 HOTA、MOTA 分别是多少？"
# The corpus now holds several papers. A budgeted pack answers a question about
# one of them, so the audit baseline must be that paper, not the whole library.
OC_SORT = "doc_2b5453384ed60b6e"


def _render_corpus(docs=None) -> str:
    blocks = docpack.load_corpus(CORPUS)
    if docs:
        blocks = [b for b in blocks if b.document_id in set(docs)]
    return "\n\n".join(
        f"[{b.cite}] ({b.section})\n"
        + (docpack.render_table(b) if b.type == "table" else b.text.strip())
        for b in blocks
        if b.text.strip()
    )


class FigureGrounding(unittest.TestCase):
    """A figure named in the question must reach the pack as an image."""

    def test_named_figure_carries_its_crop(self):
        pack = docpack.build_pack(
            CORPUS, "图 1 的 TBD 跟踪框架中包含哪些 Kalman 更新策略？", 8000,
            docpack.Counter("/home/user/agent/models/Qwen3.5-35B-A3B"), docs=[SURVEY])
        figures = [(i.reason, i.block) for i in pack.items if i.block.type == "image"]
        self.assertTrue(figures, "figure block was not packed")
        reason, block = figures[0]
        self.assertEqual(reason, "figure-anchor")
        self.assertIsNotNone(block.asset, "figure block has no crop on disk")
        self.assertIn("[image:", pack.text)

    def test_figure_description_is_indexed_as_text(self):
        blocks = docpack.load_corpus(CORPUS)
        figures = [b for b in blocks if b.type in ("image", "chart")]
        self.assertTrue(figures)
        self.assertTrue(all("[visual]" in b.text for b in figures),
                        "every figure should carry a vision description")

    def test_unnamed_figure_does_not_jump_the_queue(self):
        pack = docpack.build_pack(
            CORPUS, "OC-SORT 在 MOT20 上的 HOTA 是多少？", 8000,
            docpack.Counter("/home/user/agent/models/Qwen3.5-35B-A3B"), docs=[OC_SORT])
        self.assertNotIn("figure-anchor", {i.reason for i in pack.items})


class TableParsing(unittest.TestCase):
    def setUp(self):
        blocks = docpack.load_corpus(CORPUS)
        self.tables = {b.block_id: b for b in blocks if b.type == "table"}

    def test_colspan_is_flattened(self):
        header, body = docpack.table_to_rows(self.tables["blk_585df53aa1224584cf30"].text)
        self.assertGreaterEqual(len(header), 10)
        self.assertTrue(all(len(r) >= 10 for r in body))

    def test_same_columns_in_different_tables_are_disjoint(self):
        f1 = docpack._table_facts("Table 1. Results on MOT17-test.", *docpack.table_to_rows(self.tables["blk_74b8aedeeca2f5fed61b"].text))
        f2 = docpack._table_facts("Table 2. Results on MOT20-test.", *docpack.table_to_rows(self.tables["blk_3bcd5a3fa117584e98b3"].text))
        h1 = next(f for f in f1 if f.row.endswith("OC-SORT | HOTA↑"))
        h2 = next(f for f in f2 if f.row.endswith("OC-SORT | HOTA↑"))
        self.assertEqual(h1.value, "63.2")
        self.assertEqual(h2.value, "62.1")
        self.assertNotEqual(h1.key, h2.key)


class ClaimKeys(unittest.TestCase):
    """Facts must be identified by document + table + position, not by label alone."""

    @staticmethod
    def _table_doc(doc_id, block_id, label, value):
        return (
            f"[{doc_id}:{block_id}:p3] (results)\n"
            f"Table {label}. Results on MOT20-test.\n"
            "| Tracker | HOTA↑ | MOTA↑ |\n"
            "|---|---|---|\n"
            f"| OC-SORT | {value} | 75.5 |"
        )

    def test_same_table_number_in_two_papers_does_not_collide(self):
        full = "\n\n".join([
            self._table_doc("doc_aaa", "blk_a", 3, "62.1"),
            self._table_doc("doc_bbb", "blk_b", 3, "66.4"),
        ])
        idx = docpack.claim_index(full)
        hota = [c for c in idx.values() if c.row.endswith("OC-SORT | HOTA↑")]
        self.assertEqual(len(hota), 2)
        self.assertEqual({c.block_id for c in hota}, {"blk_a", "blk_b"})
        self.assertEqual(sorted(c.value for c in hota), ["62.1", "66.4"])

        # Dropping one paper's table must report exactly that fact as missing,
        # not silently match the surviving paper's "Table 3".
        packed = self._table_doc("doc_aaa", "blk_a", 3, "62.1")
        diff = docpack.diff_claims(full, packed)
        self.assertEqual(diff["table_missing_count"], 2)
        self.assertEqual(sorted(c["value"] for c in diff["missing"]), ["66.4", "75.5"])
        # A surviving paper's identical cell must not be reused to "fill" it.
        self.assertNotIn("62.1", [c["value"] for c in diff["missing"]])

    def test_multi_number_cells_and_blank_headers_stay_distinct(self):
        text = (
            "[doc_aaa:blk_a:p5] (ablation)\n"
            "Table 5. Results on MOT17-val.\n"
            "| Variant | MOT17-val | | |\n"
            "|---|---|---|---|\n"
            "| ORU | 66.3 | 66.4 | 66.5 |"
        )
        claims = [c for c in docpack.extract_claims(text) if c.key[0] == "table"]
        self.assertEqual([c.value for c in claims], ["66.3", "66.4", "66.5"])
        self.assertEqual(len({c.key for c in claims}), 3)


class Fidelity(unittest.TestCase):
    """A table that DID enter the pack must arrive cell-for-cell intact."""

    @classmethod
    def setUpClass(cls):
        cls.counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)
        cls.blocks = {b.block_id: b for b in docpack.load_corpus(CORPUS)}

    def test_narrow_group_header_does_not_truncate_columns(self):
        # Table 4's first row is a spanning group header narrower than the
        # data rows; using it as the header width dropped the last column.
        block = self.blocks["blk_585df53aa1224584cf30"]
        header, body = docpack.table_to_rows(block.text)
        self.assertEqual(len(header), 11)
        self.assertTrue(all(len(r) == 11 for r in body))
        # Car and Pedestrian both have a HOTA/MOTA column. Kept bare they were
        # indistinguishable, and "car HOTA" was answered from the pedestrian
        # column. tools/fix_group_headers.py restores the group names.
        self.assertIn("Car HOTA↑", header)
        self.assertIn("Pedestrian HOTA↑", header)
        self.assertIn("Car Frag↓", header)
        self.assertIn("Pedestrian Frag↓", header)
        self.assertNotIn("HOTA↑", header)
        rendered = docpack.render_table(block)
        # TrackMPNN's last column (626) is beyond the old 10-column cut.
        self.assertIn("626", rendered)

    def test_fidelity_check_flags_a_lost_cell(self):
        block = self.blocks["blk_585df53aa1224584cf30"]
        pack = docpack.Pack(question="q", budget=10 ** 6, counter_name="x",
                            items=[docpack.PackItem(block, "retrieved", 1.0)])
        self.assertTrue(docpack.table_fidelity(pack)["intact"])

        # Reproduce the pre-fix renderer, which cut every row to the width of
        # the narrow spanning header row and dropped the final column.
        def truncated(b):
            caption = docpack.table_caption(b.text)
            _, body = docpack.table_to_rows(b.text)
            lines = [caption, "| " + " | ".join([""] * 10) + " |",
                     "|" + "|".join("---" for _ in range(10)) + "|"]
            for row in body:
                lines.append("| " + " | ".join((row + [""] * 10)[:10]) + " |")
            return "\n".join(lines)

        original = docpack.render_table
        docpack.render_table = truncated
        try:
            report = docpack.table_fidelity(pack)
        finally:
            docpack.render_table = original
        self.assertFalse(report["intact"])
        self.assertEqual(report["tables_broken"], 1)
        self.assertEqual(report["broken"][0]["source_numbers"], 80)

    def test_coverage_separates_omitted_from_corrupt(self):
        pack = docpack.build_pack(CORPUS, Q_MOT20, 2000, self.counter, docs=[OC_SORT])
        blocks = [b for b in docpack.load_corpus(CORPUS) if b.document_id == OC_SORT]
        cov = docpack.table_coverage(blocks, pack)
        self.assertLess(cov["coverage"], 1.0)
        self.assertFalse(cov["complete"])
        self.assertTrue(docpack.table_fidelity(pack)["intact"])


class ConsistencyAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)
        cls.full = _render_corpus([OC_SORT])

    def test_budgeted_pack_preserves_all_table_numbers(self):
        pack = docpack.build_pack(CORPUS, Q_MOT20, 8000, self.counter, docs=[OC_SORT])
        diff = docpack.diff_claims(self.full, pack.text, Q_MOT20)
        self.assertTrue(diff["tables_consistent"], diff["missing"][:5])
        self.assertEqual(diff["table_missing_count"], 0)
        self.assertTrue(diff["consistent"], diff["missing"][:5])
        self.assertLess(len(pack.text), len(self.full))

    def test_audit_catches_swapped_tracker_values(self):
        pack = docpack.build_pack(CORPUS, Q_MOT20, 8000, self.counter, docs=[OC_SORT]).text
        mutated = pack.replace("| OC-SORT | 62.1 | 75.5 |", "| OC-SORT | 61.3 | 77.8 |", 1)
        self.assertNotEqual(pack, mutated)
        diff = docpack.diff_claims(self.full, mutated, Q_MOT20)
        self.assertFalse(diff["consistent"])
        self.assertFalse(diff["tables_consistent"])
        rows = {c["row"] for c in diff["changed"]}
        self.assertIn("table2 | MOT20-test | OC-SORT | HOTA↑", rows)
        self.assertIn("table2 | MOT20-test | OC-SORT | MOTA↑", rows)

    def test_tight_budget_reports_gap_instead_of_lying(self):
        pack = docpack.build_pack(CORPUS, Q_MOT20, 2000, self.counter, docs=[OC_SORT])
        diff = docpack.diff_claims(self.full, pack.text, Q_MOT20)
        self.assertFalse(diff["consistent"])
        self.assertGreater(diff["table_missing_count"], 0)

    def test_noise_does_not_count_as_missing(self):
        pack = docpack.build_pack(CORPUS, Q_MOT20, 8000, self.counter, docs=[OC_SORT])
        diff = docpack.diff_claims(self.full, pack.text, Q_MOT20)
        for item in diff["missing"]:
            self.assertNotIn(item["value"], {"5.1", "9691", "6", "5"})


class TableCatalog(unittest.TestCase):
    """With enough budget a comparison question must get every in-scope table."""

    def test_full_budget_includes_off_page_tables(self):
        counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)
        docs = [OC_SORT, "doc_fc01521f4d4724ba"]
        q = "OC-SORT 和 Survey 里 MOT20 的 HOTA 基线分别是多少？"
        blocks = [b for b in docpack.load_corpus(CORPUS) if b.document_id in docs]
        tight = docpack.build_pack(CORPUS, q, 16000, counter, docs=docs)
        wide = docpack.build_pack(CORPUS, q, 32000, counter, docs=docs)

        tight_cov = docpack.table_coverage(blocks, tight)
        wide_cov = docpack.table_coverage(blocks, wide)
        self.assertLess(tight_cov["coverage"], 1.0)
        self.assertEqual(wide_cov["tables_in_pack"], wide_cov["tables_in_scope"])
        self.assertTrue(wide_cov["complete"])

        # The extra tables arrive intact, not merely counted.
        self.assertTrue(docpack.table_fidelity(wide)["intact"])
        diff = docpack.diff_claims(_render_corpus(docs), wide.text, q)
        self.assertEqual(diff["table_missing_count"], 0)
        self.assertTrue(diff["tables_consistent"])


class QueryRewrite(unittest.TestCase):
    """A Chinese question gains English terms; a bad/missing service must not break it."""

    def test_chinese_question_is_rewritten(self):
        import rewrite
        terms = rewrite.rewrite("跨域场景下模型的适应性怎么评估？", CORPUS)
        self.assertTrue(terms, "local rewriter returned nothing; is 8006 up?")
        self.assertTrue(any(t.lower() in {"adaptation", "domain", "generalization"}
                            for t in terms), terms)

    def test_english_question_is_not_rewritten(self):
        import rewrite
        self.assertEqual(rewrite.rewrite("HOTA of OC-SORT on MOT20", CORPUS), [])

    def test_unreachable_service_falls_back_to_glossary(self):
        import rewrite
        # Must be an uncached question: a cache hit is returned before any
        # network call, so reusing an earlier question would not test the path.
        terms = rewrite.rewrite("未缓存的问题：遮挡与重识别如何权衡 7f3a", CORPUS,
                                url="http://127.0.0.1:9/v1", timeout=0.5)
        self.assertEqual(terms, [])

    def test_generic_terms_are_dropped(self):
        blocks = [b for b in docpack.load_corpus(CORPUS) if b.document_id == "doc_3c9458961a9960ef"]
        # "tracking" appears in ~11% of this paper's blocks, above the 8% cut;
        # a dataset name that never appears locally must survive the filter.
        kept = docpack._discriminative(["tracking", "MOT20", "cross-domain", "HOTA"], blocks)
        self.assertNotIn("tracking", kept)
        self.assertIn("MOT20", kept)

    def test_pack_with_rewrite_still_respects_budget(self):
        counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)
        pack = docpack.build_pack(CORPUS, Q_MOT20, 8000, counter, docs=[OC_SORT])
        self.assertLessEqual(counter(pack.text), 8000)


class DenseIndexCache(unittest.TestCase):
    """A block whose text changed must invalidate the cached vectors."""

    def test_fingerprint_changes_with_text(self):
        import hybrid
        a = hybrid.DenseIndex.fingerprint_of([("b1", "caption only")])
        b = hybrid.DenseIndex.fingerprint_of([("b1", "caption only\n[visual] a chart")])
        self.assertNotEqual(a, b)

    def test_same_text_keeps_fingerprint(self):
        import hybrid
        items = [("b1", "one"), ("b2", "two")]
        self.assertEqual(hybrid.DenseIndex.fingerprint_of(items),
                         hybrid.DenseIndex.fingerprint_of(list(items)))

    def test_doc_scoped_pack_does_not_shrink_the_shared_cache(self):
        """The cache is per corpus; a one-document question must not rewrite it."""
        import hybrid
        counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)
        docpack.build_pack(CORPUS, Q_MOT20, 8000, counter, docs=[OC_SORT], retrieval="dense")
        full = len([b for b in docpack.load_corpus(CORPUS) if b.text.strip()])
        cached = len(hybrid.DenseIndex.load(hybrid.cache_path(CORPUS)).ids)
        self.assertEqual(cached, full)


class PackBudget(unittest.TestCase):
    def test_respects_token_budget(self):
        counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)
        for budget in (2000, 8000):
            pack = docpack.build_pack(CORPUS, Q_MOT20, budget, counter)
            self.assertLessEqual(counter(pack.text), budget)

    def test_identical_question_is_deterministic(self):
        counter = docpack.Counter(docpack.DEFAULT_TOKENIZER)
        a = docpack.build_pack(CORPUS, Q_MOT20, 8000, counter)
        b = docpack.build_pack(CORPUS, Q_MOT20, 8000, counter)
        self.assertEqual([i.block.cite for i in a.items], [i.block.cite for i in b.items])


if __name__ == "__main__":
    unittest.main()


class DerivedArithmeticTest(unittest.TestCase):
    """The judge cannot re-read a table, so stated subtraction must be checked.

    Measured on the six-paper corpus: with both operands printed ("BoT-SORT-ReID
    63.3, ByteTrack 61.3"), the model answered "差值为 1.9". Nothing in the
    pipeline could catch it because the judge only sees sub-answers. These are
    unit tests for the repair, not for the model.
    """

    def test_correct_statement_is_left_alone(self):
        import subagents
        text, fixes = subagents.verify_derived(
            "两者在 HOTA 上相差多少？", "两者相差 2.0。", "63.3 61.3")
        self.assertEqual(text, "两者相差 2.0。")
        self.assertEqual(fixes, [])

    def test_wrong_difference_is_recomputed(self):
        import subagents
        text, fixes = subagents.verify_derived(
            "两者在 HOTA 上相差多少？",
            "BoT-SORT-ReID 的 HOTA 为 63.3，ByteTrack 的 HOTA 为 61.3。两者差值为 **1.9**。",
            "63.3 61.3")
        self.assertIn("2.0", text)
        self.assertNotIn("1.9", text)
        self.assertEqual(len(fixes), 1)

    def test_no_difference_question_is_untouched(self):
        import subagents
        text, fixes = subagents.verify_derived(
            "哪个最高？", "最高的是 63.3，相差 1.9。", "63.3 61.3")
        self.assertEqual(fixes, [])

    def test_written_equation_is_corrected(self):
        import subagents
        text, fixes = subagents.fix_arithmetic("计算：63.3 - 61.3 = 1.9")
        self.assertIn("2.0", text)
        self.assertEqual(len(fixes), 1)


if __name__ == "__main__":
    unittest.main()


class VisualBlocksAreIndexable(unittest.TestCase):
    """A figure block with no caption must still be reachable by retrieval.

    Measured: 44 of 65 figure crops in the six-paper corpus carried an empty
    text and were skipped by the indexer, so the vision description written by
    vlm_caption.py never reached any pack even though the PNG existed.
    """

    CORPUS = Path("/home/user/agent/DSH/workspace/corpus-wide")

    @unittest.skipUnless((CORPUS / "indexes" / "search.sqlite3").exists(),
                         "wide corpus not present")
    def test_every_described_figure_is_in_the_index(self):
        blocks = docpack.load_corpus(self.CORPUS)
        visual = [b for b in blocks if b.type in ("image", "chart")]
        self.assertGreater(len(visual), 0)
        undescribed = [b for b in visual if "[visual]" not in b.text]
        self.assertEqual(undescribed, [], f"{len(undescribed)} figure blocks are not indexable")
        self.assertEqual([b for b in visual if b.text.count("[visual]") > 1], [])

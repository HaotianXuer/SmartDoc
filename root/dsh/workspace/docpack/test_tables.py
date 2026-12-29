#!/usr/bin/env python3
"""Regression tests for cross-page / cross-slide table stitching."""
import unittest

import docpack
import tables


def tb(block_id, page, html, doc="d"):
    return tables.TableBlock(block_id, doc, page, html)


A = ('<table><tr><td>Tracker</td><td>HOTA</td><td>MOTA</td></tr>'
     '<tr><td>A</td><td>1.0</td><td>1.1</td></tr></table>Table 5. Results on MOT20.')
B = ('<table><tr><td>Tracker</td><td>HOTA</td><td>MOTA</td></tr>'
     '<tr><td>B</td><td>2.0</td><td>2.1</td></tr></table>Table 5 (continued).')
C = ('<table><tr><td>Tracker</td><td>HOTA</td><td>MOTA</td></tr>'
     '<tr><td>C</td><td>3.0</td><td>3.1</td></tr></table>Table 6. Ablation.')


class SplitTableMerge(unittest.TestCase):
    def test_continued_table_is_joined(self):
        out, report = tables.stitch([tb("b1", 3, A), tb("b2", 4, B)])
        self.assertEqual(len(out), 1)
        self.assertEqual(report[0]["grounds"][0:1], ["page_gap"])
        html = out[0].html
        self.assertIn("1.0", html)
        self.assertIn("2.0", html)
        self.assertIn("Table 5. Results on MOT20.", html)

    def test_no_row_is_lost_when_header_repeats(self):
        out, _ = tables.stitch([tb("b1", 3, A), tb("b2", 4, B)])
        block = docpack.Block("b1", "d", "w", "t", "s", 3, out[0].html, "table")
        rendered = docpack.render_table(block)
        for value in ("1.0", "1.1", "2.0", "2.1"):
            self.assertIn(value, rendered)
        self.assertEqual(rendered.count("Tracker"), 1)

    def test_two_different_tables_are_not_joined(self):
        out, report = tables.stitch([tb("b1", 3, A), tb("b2", 4, C)])
        self.assertEqual(len(out), 2)
        self.assertEqual(report, [])

    def test_distant_pages_are_not_joined(self):
        out, _ = tables.stitch([tb("b1", 3, A), tb("b2", 9, B)])
        self.assertEqual(len(out), 2)

    def test_other_documents_are_not_joined(self):
        out, _ = tables.stitch([tb("b1", 3, A, "d1"), tb("b2", 4, B, "d2")])
        self.assertEqual(len(out), 2)

    def test_roman_numbering_is_a_table_number(self):
        # StrongSORT prints "TABLE IV" / "TABLE V" with only a rule under the
        # header, so MinerU gives both blocks the same header row. Matching only
        # digits made both look numberless and the same-page repeated-header
        # rule fused them into one 47-row table.
        four = A.replace("Table 5. Results on MOT20.", "TABLE IV: Comparison on MOT17 test set.")
        five = B.replace("Table 5 (continued).", "TABLE V: Comparison on MOT20 test set.")
        out, report = tables.stitch([tb("b1", 8, four), tb("b2", 8, five)])
        self.assertEqual(len(out), 2)
        self.assertEqual(report, [])
        self.assertIsNotNone(tables.TABLE_NUMBER.search(five))

    def test_same_page_continuation_still_joins(self):
        # The same-page rule must not break a genuine two-column continuation,
        # which does repeat its number.
        out, report = tables.stitch([tb("b1", 8, A), tb("b2", 8, B)])
        self.assertEqual(len(out), 1)
        self.assertIn("2.0", out[0].html)


if __name__ == "__main__":
    unittest.main()

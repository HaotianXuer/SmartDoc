import tempfile
import unittest
from pathlib import Path

from document_agent.evidence import CrossShardResolver, find_quote, validate_reader, validate_statements
from document_agent.model import InvalidOutput, Settings
from document_agent.planning import ContextManager, Shard, ShardPlanner, Span, make_plan
from document_agent.ingestion import Ingestion
from document_agent.storage import Missing, Store, contained
from document_agent.tests.support import ExactBytes, FixtureParser, ScriptedBackend, fill, text, title


class UnitTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.work = tempfile.TemporaryDirectory(prefix="document-agent-unit-")
        self.addCleanup(self.work.cleanup)
        self.root = Path(self.work.name)
        self.store = Store(self.root / "store")
        self.docs = {}
        self.parser = FixtureParser(self.docs)
        self.tok = ExactBytes()
        self.ingestion = Ingestion(self.store, self.tok, self.parser)
        self.settings = Settings(self.root, self.root, "unused", "fixture", 100000, effective_context=6000,
                                 output_tokens=1000, safety_tokens=20, max_retries=0)
        self.context = ContextManager(self.settings, self.tok, ScriptedBackend())
        await self.context.initialize()

    def put(self, label, blocks, workspace="team", doc_id=None, **document):
        self.docs[label] = {"blocks": blocks, **document}
        path = self.root / (label + ".html")
        path.write_text(label)
        return self.ingestion.ingest(path, workspace, doc_id=doc_id)

    async def test_registry_idempotent_and_version_specific(self):
        old = self.put("policy", [text("Old policy.")])
        self.assertEqual(old, self.put("policy", [text("Old policy.")]))
        self.assertEqual(self.parser.calls, 1)
        new = self.put("revision", [text("New policy.")], doc_id=old["doc_id"])
        self.assertEqual(old["doc_id"], new["doc_id"])
        self.assertNotEqual(old["version_id"], new["version_id"])
        self.assertEqual([new], self.store.list_versions("team"))
        self.assertEqual(2, len(self.store.list_versions("team", current=False)))
        with self.assertRaises(Missing):
            self.store.version("other", old["version_id"])
        self.store.archive("team", old["doc_id"])
        self.assertEqual([], self.store.list_versions("team"))
        self.assertEqual(old, self.store.version("team", old["version_id"], historical=True))

    async def test_index_sections_versions_and_search(self):
        v = self.put("outline", [title("2 Main"), text("定位短语和分段"), title("2.1 Details"),
                                 text("Detailed clause."), text("Definition is defined as voltage.")])
        blocks, sections, _ = self.store.index("team", v["version_id"])
        parent = next(s for s in sections if s["title"] == "2 Main")
        child = next(s for s in sections if s["title"] == "2.1 Details")
        self.assertEqual(parent["section_id"], child["parent_id"])
        self.assertEqual([0, 4], parent["block_range"])
        self.assertEqual(blocks[2]["block_id"], blocks[1]["next_id"])
        self.assertEqual(blocks[1]["block_id"], blocks[2]["prev_id"])
        self.assertEqual([blocks[1]], self.store.search("team", [v["version_id"]], "定位短语"))
        self.assertEqual([blocks[-1]["block_id"]], v["global_context"]["definition_block_ids"])

    async def test_scope_does_not_filter_explicit_all_or_infer_ambiguous(self):
        a = self.put("first", [text("Words singular.")])
        b = self.put("second", [text("Another subject.")])
        with self.assertRaises(ValueError):
            make_plan(self.store, "team", "session", "这个文档怎么样")
        plan, _ = make_plan(self.store, "team", "session", "查全部文档")
        self.assertEqual({a["version_id"], b["version_id"]}, {v["version_id"] for v in plan["snapshot"]})
        with self.assertRaises(Missing):
            make_plan(self.store, "other", "session", "selected", version_ids=[b["version_id"]])

    async def test_shards_reconstruct_every_character_and_budget(self):
        v = self.put("long", [title("2 Introduction"), text(fill(180)), text(fill(230)), title("8 Deployment"),
                              text("Conditions are limited. " * 320), text("The last line must be read.")])
        blocks, sections, _ = self.store.index("team", v["version_id"])
        plan, _ = make_plan(self.store, "team", "sid", "Find limits.")
        by_id = {b["block_id"]: b for b in blocks}
        nav = self.context.navigation(v, sections, by_id)
        planner = ShardPlanner(self.context)
        shards = planner.build(plan, v, blocks, nav)
        self.assertGreater(len(shards), 3)
        self.assertTrue(any(shard.overlap for shard in shards))
        self.assertTrue(all(not shard.blocked_reason for shard in shards))
        self.assertTrue(all(self.context.fit(self.context.reader(plan, v, nav, by_id, shard)) for shard in shards))
        self.assertEqual("".join(b["text"] for b in blocks), "".join(
            by_id[s.block_id]["text"][s.start:s.end] for shard in shards for s in shard.core))

    async def test_table_split_preserves_row_offsets_and_header(self):
        table = "<table><thead><tr><th>Mode</th><th>V</th></tr></thead><tbody>"
        table += "".join(f"<tr><td>Mode {i}</td><td>{i} V</td></tr>" for i in range(260))
        table += "</tbody></table>Table 1. Voltage is measured in V."
        v = self.put("table", [text(table, type="table")])
        blocks, sections, assets = self.store.index("team", v["version_id"])
        plan, _ = make_plan(self.store, "team", "sid", "Find voltage.")
        planner = ShardPlanner(self.context)
        shards = planner.build(plan, v, blocks, {})
        self.assertGreater(len(shards), 3)
        self.assertTrue(all(not s.blocked_reason for s in shards))
        self.assertEqual("structured_table", assets[0]["provenance"])
        for shard in shards[1:]:
            part = self.context.span_data(shard.core[0], {blocks[0]["block_id"]: blocks[0]}, "core")
            self.assertIn("<th>V</th>", part["table_header"])
            self.assertIn("Voltage is measured", part["table_caption"])
            self.assertTrue(table[:shard.core[0].start].endswith("</tr>"))

    async def test_unsplittable_formula_is_explicit(self):
        v = self.put("formula", [text("x" * 9000, type="equation")])
        blocks, _, _ = self.store.index("team", v["version_id"])
        plan, _ = make_plan(self.store, "team", "sid", "Find expression.")
        self.assertIsNotNone(ShardPlanner(self.context).build(plan, v, blocks, {})[0].blocked_reason)

    async def test_table_continuation_retains_both_original_positions(self):
        v = self.put("continued", [
            text("<table><tr><th>Mode</th><th>Voltage</th></tr><tr><td>A</td><td>4 V</td></tr></table>Table 2", type="table"),
            text("<table><tr><td>B</td><td>8 V</td></tr></table>Table 2 continued", type="table", page_index=1),
        ], pages=2)
        blocks, _, _ = self.store.index("team", v["version_id"])
        self.assertEqual(blocks[0]["block_id"], blocks[1]["continued_from"])
        self.assertEqual([1, 2], [b["page"] for b in blocks])
        self.assertIn("Voltage", self.context.span_data(ShardPlanner.span(blocks[1]),
                                                       {b["block_id"]: b for b in blocks}, "core")["table_header"])
        data = {"findings": [{"claim": "B uses 8 V.", "type": "observed_fact",
                             "source_spans": [{"block_id": blocks[1]["block_id"], "quote": "<td>B</td><td>8 V</td>"}]}]}
        result, _ = validate_reader(data, version=v, blocks={b["block_id"]: b for b in blocks},
                                     shard=Shard((ShardPlanner.span(blocks[1]),)))
        cited = result[0]["source_spans"]
        self.assertTrue(any(s.get("source_role") == "table_header" and s["page"] == 1 for s in cited))
        self.assertTrue(any(s.get("source_role") == "table_caption" and s["page"] == 2 for s in cited))

    async def test_path_traversal_and_missing_page_are_disclosed(self):
        with self.assertRaises(ValueError):
            contained(self.root, "../outside")
        with self.assertRaises(ValueError):
            self.put("traversal", [text("", type="image", asset_path="../../outside.png")])
        self.assertFalse(self.store.list_versions("team"))
        v = self.put("pages", [text("Page one.", page_index=0), text("Page three.", page_index=2)], pages=3)
        self.assertEqual("ready_partial", v["status"])
        self.assertEqual([2], v["issues"][0]["empty_or_missing_pages"])

    async def test_quote_normalization_is_reversible(self):
        self.assertEqual((2, 7), find_quote("a 1 \t V b", "1 V"))
        self.assertIsNone(find_quote("Term is 43 V.", "Term is 42 V."))

    async def test_incomplete_input_cannot_support_a_document_wide_absence_claim(self):
        quoted = {"evidence_id": "e1", "source_spans": [{"quote": "The motor runs at 12 V."}]}
        output = {"insufficient": False, "statements": [
            {"text": "The table does not report the charging voltage.", "type": "inference", "evidence_ids": ["e1"]},
            {"text": "The motor runs at 12 V.", "type": "observed_fact", "evidence_ids": ["e1"]},
        ]}
        facts, insufficient, notes = validate_statements(output, [quoted], complete_input=False)
        self.assertFalse(insufficient)
        self.assertEqual(["The motor runs at 12 V."], [fact["text"] for fact in facts])
        self.assertTrue(notes)

    async def test_evidence_requires_original_delivered_interval(self):
        v = self.put("quote", [text("40 V is historic. Current value: 42 V.")])
        blocks, _, _ = self.store.index("team", v["version_id"])
        block = blocks[0]
        bid = block["block_id"]
        shard = Shard((Span(bid, 17, len(block["text"])),))
        response = {"findings": [{"claim": "4", "type": "observed_fact",
                                  "source_spans": [{"block_id": bid, "quote": "40 V is historic"}]}]}
        with self.assertRaises(InvalidOutput):
            validate_reader(response, version=v, blocks={bid: block}, shard=shard)
        response["findings"][0]["source_spans"][0]["quote"] = "42 V"
        evidence, _ = validate_reader(response, version=v, blocks={bid: block}, shard=shard)
        span = evidence[0]["source_spans"][0]
        self.assertEqual("42 V", block["text"][span["start"]:span["end"]])

    async def test_synthesis_refuses_numeric_and_pointer_hallucination(self):
        evidence = [{"evidence_id": "e1", "source_spans": [{"quote": "初始条件下为30%。"}]}]
        answer = {"statements": [{"text": "初始条件下为90%。", "type": "observed_fact", "evidence_ids": ["e1"]}],
                  "insufficient": False}
        with self.assertRaises(InvalidOutput):
            validate_statements(answer, evidence)
        answer["statements"][0]["text"] = "初始条件下为30%。"
        self.assertEqual("初始条件下为30%。", validate_statements(answer, evidence)[0][0]["text"])
        answer["statements"][0]["evidence_ids"] = ["another"]
        with self.assertRaises(InvalidOutput):
            validate_statements(answer, evidence)

    async def test_reference_resolver_respects_snapshot(self):
        v = self.put("repair", [title("8 Deployment"), text("Actual limit.")])
        index = self.store.index("team", v["version_id"])
        resolver = CrossShardResolver({v["version_id"]: index})
        requests = [{"version_id": v["version_id"], "reference": "8 Deployment"},
                    {"version_id": "foreign", "reference": "Actual limit."}]
        reads, unresolved = resolver.reconcile(requests, [], set())
        self.assertEqual(1, len(reads))
        self.assertEqual(2, len(reads[0][1]))
        self.assertEqual("outside task snapshot", unresolved[0]["reason"])

    async def test_reference_aliases_merge_into_one_bounded_read(self):
        v = self.put("aliases", [title("8 Deployment"), text("Actual limit.")])
        key = v["version_id"]
        resolver = CrossShardResolver({key: self.store.index("team", key)})
        requests = [{"version_id": key, "reference": name} for name in
                    ("第八章", "Section 8 for applicability conditions", "8 Deployment")]
        seen = set()
        reads, missing = resolver.reconcile(requests, [], seen)
        self.assertFalse(missing)
        self.assertEqual(1, len(reads))
        self.assertEqual([], resolver.reconcile(requests, [], seen)[0])

    async def test_arithmetic_is_calculated_from_bound_operands(self):
        evidence = [
            {"evidence_id": "e1", "source_spans": [{"quote": "Preparation lasts 12 minutes."}]},
            {"evidence_id": "e2", "source_spans": [{"quote": "Completion lasts 31 minutes."}]},
        ]
        calculation = {"operation": "sum", "unit": "min", "operands": [
            {"evidence_id": "e1", "value": "12"}, {"evidence_id": "e2", "value": "31"},
        ]}
        result = {"statements": [{"text": "Total duration.", "type": "inference",
                                  "evidence_ids": ["e1", "e2"], "calculation": calculation}], "insufficient": False}
        self.assertIn("12 + 31 = 43 min", validate_statements(result, evidence)[0][0]["text"])
        calculation["operands"][1]["value"] = "37"
        with self.assertRaises(InvalidOutput):
            validate_statements(result, evidence)

    async def test_html_source_resources_retained(self):
        self.docs["<p>Short title</p><table><tr><td>42 V</td></tr></table>"] = {"blocks": [text("Short title")]}
        path = self.root / "plain.html"
        path.write_text(next(iter(self.docs)))
        v = self.ingestion.ingest(path, "team")
        blocks, _, assets = self.store.index("team", v["version_id"])
        self.assertEqual(["text", "table"], [b["type"] for b in blocks])
        self.assertIn("42 V", self.store.asset_path(v, assets[0]).read_text())

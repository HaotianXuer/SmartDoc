import json, subprocess, sys
Q = {
 "mot20": ("OC-SORT 和 ByteTrack 在 MOT20 上的 HOTA、MOTA 分别是多少？", "doc_2b5453384ed60b6e"),
 "kitti": ("OC-SORT 在 KITTI-test 上的 HOTA 和 MOTA 是多少？", "doc_2b5453384ed60b6e"),
 "dance": ("DanceTrack 上 OC-SORT 的 HOTA 是多少？和 ByteTrack 比呢？", "doc_2b5453384ed60b6e"),
 "ablation": ("ORU 和 OCM 消融在 DanceTrack-val 上带来多少提升？", "doc_2b5453384ed60b6e"),
 "method": ("OC-SORT 的 ORU 和 OCM 分别解决什么问题？", "doc_2b5453384ed60b6e"),
}
budgets = [8000, 12000]
rows = []
for name, (q, doc) in Q.items():
    for b in budgets:
        out = f"out/audit_{name}_{b}.json"
        subprocess.run([sys.executable, "docpack.py", "audit", q, "--budget", str(b),
                        "--docs", doc, "--out", out], check=True, capture_output=True)
        r = json.load(open(out))
        d = r["pack_vs_full"]
        rows.append({
            "q": name, "budget": b, "doc": doc,
            "pack_tokens": r["pack"]["tokens"], "blocks": r["pack"]["blocks"],
            "ratio": r["compression_ratio"],
            "consistent": d["consistent"], "tables_ok": d["tables_consistent"],
            "table_missing": d["table_missing_count"],
            "relevant_missing": d["missing_relevant_count"],
            "intact": r["fidelity"]["intact"],
            "coverage": r["coverage"]["coverage"],
        })
json.dump(rows, open("out/matrix_results.json", "w"), indent=2, ensure_ascii=False)
print(json.dumps(rows, indent=2, ensure_ascii=False))
print()
for x in rows:
    print(f"{x['q']:9s} b={x['budget']:6d} pack={x['pack_tokens']:6d} blk={x['blocks']:3d} "
          f"ratio={x['ratio']:.3f} ok={x['consistent']} tbl={x['tables_ok']} "
          f"miss={x['table_missing']}/{x['relevant_missing']} "
          f"fid={x['intact']} cov={x['coverage']:.2f}")

"""Retrieval-stage recall, independent of the pack budget.

The earlier numbers mixed two failures: "retriever never found the table" and
"retriever found it but the budget dropped it". This measures only the first,
by asking for the table's rank in the full fused ordering.
"""
import json,sys,sqlite3
sys.path.insert(0,'/home/user/agent/DSH/workspace/docpack')
import docpack, hybrid
from pathlib import Path

C=Path('/home/user/agent/DSH/workspace/paperweave-trial')
blocks=docpack.load_corpus(C); by={b.block_id:b for b in blocks}
conn=sqlite3.connect(C/'indexes'/'search.sqlite3')

def rankings(q, docs):
    ids={b.block_id for b in blocks if b.document_id in docs}
    extra,eng=hybrid.expand_query(q)
    kw=list(dict.fromkeys(docpack._keywords(q)+hybrid._keywords_en(extra)))
    lex={k:v for k,v in docpack._fts_hits(conn,docpack._ft_query(kw),limit=500).items() if k in ids}
    dense={}
    if ids:
        sub=[by[i] for i in ids]
        idx=hybrid.ensure_dense_index(C,sub)
        dense={k:v for k,v in idx.search(eng,k=500).items() if k in ids}
    return lex, dense, hybrid.rrf_fuse([lex,dense],limit=500)

def rerank(q, cand, topn=60):
    """Precision booster: re-score the fused candidates by dense similarity."""
    sub=[by[i] for i in cand]
    idx=hybrid.ensure_dense_index(C,sub)
    extra,eng=hybrid.expand_query(q)
    d=idx.search(eng,k=len(sub))
    return list(d)

sys.path.insert(0,'/home/user/agent/DSH/workspace/docpack/out')
from ab_tables_zh import tables as _  # noqa - not importable; rebuilt below

CASES=[]
# table cases built the same way as ab_tables_zh
tabs=[b for b in blocks if b.type=='table' and docpack.numeric_cells(b.text)]
def zh_q(b):
    cap=docpack.table_caption(b.text).lower(); parts=[]
    if 'ablation' in cap or 'influence' in cap: parts.append('消融实验')
    if 'initialization' in cap: parts.append('轨迹初始化策略')
    if 'appearance' in cap or 'feature' in cap: parts.append('外观特征更新')
    if 'kalman' in cap: parts.append('卡尔曼滤波的参数设置')
    if 'matching' in cap or 'distance' in cap: parts.append('匹配策略')
    if 'post-processing' in cap: parts.append('后处理')
    if 'characteristic' in cap or 'dataset' in cap: parts.append('数据集规模')
    if not parts: parts.append('实验结果')
    ds=[d for d in ('MOT17','MOT20','DanceTrack','KITTI') if d.lower() in cap or d in b.text]
    return '、'.join(parts)+'里，'+(('/'.join(ds)+' 上') if ds else '')+'各项指标分别是多少？'
for t in tabs: CASES.append((zh_q(t),[t.document_id],t.block_id,'table'))

res={'bm25':[], 'dense':[], 'hybrid':[], 'hybrid+dense_rerank':[]}
for q,docs,gold,kind in CASES:
    lex,dense,fused=rankings(q,docs)
    for mode,order in (('bm25',list(lex)),('dense',list(dense)),('hybrid',list(fused))):
        res[mode].append(order.index(gold)+1 if gold in order else None)
    rr=rerank(q,list(fused)[:60])
    res['hybrid+dense_rerank'].append(rr.index(gold)+1 if gold in rr else None)

def summarize(xs):
    n=len(xs); hit=[x for x in xs if x]
    return f"recall@60={sum(1 for x in xs if x and x<=60)}/{n}  recall@200={sum(1 for x in xs if x and x<=200)}/{n}  medrank={sorted(hit)[len(hit)//2] if hit else '-'}"
print('--- table retrieval (29 tables, Chinese-only questions) ---')
for m,v in res.items(): print(f"{m:20s} {summarize(v)}")
json.dump(res,open('/home/user/agent/DSH/workspace/docpack/out/retrieval_rank.json','w'),indent=2)

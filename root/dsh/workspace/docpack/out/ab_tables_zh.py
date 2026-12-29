"""Large-scale, objective check: can a Chinese-only question find its table?

For every numeric table, build a question from Chinese glossary words that
describe what the table holds (metrics, datasets, ablation/init/appearance),
with NO verbatim English sentence from the table. Then measure recall of the
table block under each retriever. No hand-picked gold, no model in the loop.
"""
import json,sys
sys.path.insert(0,'/home/user/agent/DSH/workspace/docpack')
import docpack, hybrid
from pathlib import Path

C=Path('/home/user/agent/DSH/workspace/paperweave-trial')
blocks=docpack.load_corpus(C)
tables=[b for b in blocks if b.type=='table' and docpack.numeric_cells(b.text)]
cnt=docpack.Counter(docpack.DEFAULT_TOKENIZER)

def zh_question(b):
    cap=docpack.table_caption(b.text).lower()
    parts=[]
    if 'ablation' in cap or 'influence' in cap: parts.append('消融实验')
    if 'initialization' in cap: parts.append('轨迹初始化策略')
    if 'appearance' in cap or 'feature' in cap: parts.append('外观特征更新')
    if 'kalman' in cap: parts.append('卡尔曼滤波的参数设置')
    if 'matching' in cap or 'distance' in cap: parts.append('匹配策略')
    if 'post-processing' in cap: parts.append('后处理')
    if 'components' in cap or 'tracking-by-detection' in cap: parts.append('跟踪器组件对比')
    if 'characteristic' in cap: parts.append('数据集规模与特性')
    elif 'dataset' in cap: parts.append('数据集')
    if not parts: parts.append('实验结果')
    # A table whose caption names a specific thing must not inherit a generic
    # label from an earlier branch; keep the most specific phrase only.
    parts=parts[:2]
    ds=[d for d in ('MOT17','MOT20','DanceTrack','KITTI') if d.lower() in cap or d in b.text]
    q='、'.join(parts)+'里，'+(('/'.join(ds)+' 上') if ds else '')+'各项指标分别是多少？'
    return q

rows=[]
for t in tables:
    q=zh_question(t)
    rec={}
    for mode in ('bm25','dense','hybrid'):
        p=docpack.build_pack(C,q,8000,cnt,docs=[t.document_id],retrieval=mode)
        ids=[i.block.block_id for i in p.items]
        rec[mode]={'hit':t.block_id in ids,
                   'rank':ids.index(t.block_id)+1 if t.block_id in ids else None}
    rows.append({'table':t.cite,'q':q,'modes':rec})
json.dump(rows,open('/home/user/agent/DSH/workspace/docpack/out/ab_tables_zh.json','w'),ensure_ascii=False,indent=2)
for m in ('bm25','dense','hybrid'):
    hit=sum(1 for r in rows if r['modes'][m]['hit'])
    ranks=[r['modes'][m]['rank'] for r in rows if r['modes'][m]['rank']]
    print(f"{m:7s} table-recall={hit}/{len(rows)}  median-rank={sorted(ranks)[len(ranks)//2] if ranks else '-'}")
print()
for r in rows:
    if not r['modes']['hybrid']['hit']:
        print('MISS hybrid:', r['table'], '|', r['q'][:50])

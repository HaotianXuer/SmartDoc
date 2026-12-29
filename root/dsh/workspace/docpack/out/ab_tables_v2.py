"""Table recall / rank for the same 29 tables, all six retrieval modes.

Questions are generated from caption-derived Chinese phrases only, so no
hand-picked gold and no English sentence copied from the table.
"""
import json,sys
sys.path.insert(0,'/home/user/agent/DSH/workspace/docpack')
import docpack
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
    parts=parts[:2]
    ds=[d for d in ('MOT17','MOT20','DanceTrack','KITTI') if d.lower() in cap or d in b.text]
    return '、'.join(parts)+'里，'+(('/'.join(ds)+' 上') if ds else '')+'各项指标分别是多少？'

MODES=[('bm25','bm25',False),('bm25+rw','bm25',True),('dense','dense',False),
       ('dense+rw','dense',True),('hybrid','hybrid',False),('hybrid+rw','hybrid',True)]
rows=[]
for t in tables:
    q=zh_question(t); rec={}
    for name,mode,rw in MODES:
        p=docpack.build_pack(C,q,8000,cnt,docs=[t.document_id],retrieval=mode,rewrite=rw)
        ids=[i.block.block_id for i in p.items]
        rec[name]={'hit':t.block_id in ids,
                   'rank':ids.index(t.block_id)+1 if t.block_id in ids else None}
    rows.append({'table':t.cite,'q':q,'modes':rec})
json.dump(rows,open('/home/user/agent/DSH/workspace/docpack/out/ab_tables_zh_rewrite_v2.json','w'),
          ensure_ascii=False,indent=2)
for name,_,_ in MODES:
    hit=sum(1 for r in rows if r['modes'][name]['hit'])
    ranks=sorted(r['modes'][name]['rank'] for r in rows if r['modes'][name]['rank'])
    print(f"{name:10s} recall={hit}/{len(rows)} median-rank={ranks[len(ranks)//2] if ranks else '-'}")
print()
for r in rows:
    if not r['modes']['hybrid+rw']['hit']:
        print('MISS hybrid+rw:', r['table'], '|', r['q'])

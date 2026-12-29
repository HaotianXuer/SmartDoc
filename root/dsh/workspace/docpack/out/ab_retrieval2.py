import json,sys
sys.path.insert(0,'/home/user/agent/DSH/workspace/docpack')
import docpack, hybrid
from pathlib import Path
C=Path('/home/user/agent/DSH/workspace/paperweave-trial')
blocks=docpack.load_corpus(C); by={b.block_id:b for b in blocks}

# Gold blocks found by grepping the corpus text, not by trusting a model.
CASES=[
 ("MOT20 上各 tracker 的 HOTA 和 MOTA 分别是多少？",
  ['doc_2b5453384ed60b6e'], ['blk_3bcd5a3fa117584e98b3','blk_a41ec10f26f239d477dd']),
 ("DanceTrack 数据集一共多少段视频，划分比例如何？",
  ['doc_fc01521f4d4724ba'], ['blk_c58c223524a90ef56540']),
 ("消融实验里 ORU 和 OCM 分别带来多少提升？",
  ['doc_2b5453384ed60b6e'], ['blk_945ed108921316f5b119','blk_fb79ade4e4339fd041c5']),
 ("这文章说它比 SORT 强在哪，MOT20 高了几个点？",
  ['doc_fc01521f4d4724ba'], ['blk_3c24c69c7e2bafee5b6b']),
 ("卡尔曼滤波的状态向量用哪几个量，为什么？",
  ['doc_fc01521f4d4724ba'], ['blk_695e8777c27668811f10']),
 ("跨域指代跟踪基准里包含哪些数据集，各多少视频？",
  ['doc_3c9458961a9960ef'], ['blk_402d10bfdc0c81bf191e','blk_129ef220637019f518f9']),
 ("外观特征更新策略里 EMA 和特征库谁更好？",
  ['doc_fc01521f4d4724ba'], ['blk_74970faf1fda1da353a5']),
 ("OC-SORT 在 KITTI 上的 HOTA 是多少？",
  ['doc_2b5453384ed60b6e'], ['blk_585df53aa1224584cf30']),
]
cnt=docpack.Counter(docpack.DEFAULT_TOKENIZER)
rows=[]
for q,docs,gold in CASES:
    rec={}
    for mode in ('bm25','dense','hybrid'):
        p=docpack.build_pack(C,q,8000,cnt,docs=docs,retrieval=mode)
        ids=[i.block.block_id for i in p.items]
        hit=[g for g in gold if g in ids]
        rank=min((ids.index(g)+1 for g in gold if g in ids), default=None)
        rec[mode]={'hit':len(hit),'of':len(gold),'first_rank':rank,'blocks':len(ids),'tokens':cnt(p.text)}
    rows.append({'q':q,'gold':gold,'modes':rec})
    print(f"{q[:24]:26s} " + "  ".join(f"{m}:{rec[m]['hit']}/{rec[m]['of']}@{rec[m]['first_rank']}" for m in rec),flush=True)
json.dump(rows,open('/home/user/agent/DSH/workspace/docpack/out/ab_retrieval2.json','w'),ensure_ascii=False,indent=2)
for m in ('bm25','dense','hybrid'):
    full=sum(1 for r in rows if r['modes'][m]['hit']==r['modes'][m]['of'])
    part=sum(r['modes'][m]['hit'] for r in rows)
    ranks=[r['modes'][m]['first_rank'] for r in rows if r['modes'][m]['first_rank']]
    print(f"{m:7s} all-gold={full}/{len(rows)}  gold-recall={part}/{sum(len(r['gold']) for r in rows)}  median-rank={sorted(ranks)[len(ranks)//2] if ranks else '-'}")

"""Chinese-only retrieval benchmark, rebuilt with verified gold.

Three defects in the earlier version are fixed here, because each one silently
capped the achievable score:

1. `blk_402d10bfdc8c81bf191e` did not exist - the id was `...0c81...`. A gold
   block that cannot be retrieved makes that question unwinnable.
2. "多少段视频和多少个标注框" asked for annotated boxes, a number this paper
   never reports (its Table 1 has Videos / Frames / Exprs). Reworded to what the
   paper actually states.
3. Two golds pointed at the wrong evidence: "遮挡下轨迹怎么恢复" was pinned to the
   DanceTrack results table, and "跨域适应性怎么评估" to the construction-statistics
   table. Both are now pinned to the prose that answers them.

Gold rules: every block must exist, and must contain the answer, not merely share
a topic. Rank is the position of the first gold block in the packed order.
"""
import json,sys
sys.path.insert(0,'/home/user/agent/DSH/workspace/docpack')
import docpack
from pathlib import Path
C=Path('/home/user/agent/DSH/workspace/paperweave-trial')

CASES=[
 ("多目标跟踪里，哪个方法在拥挤场景表现最好？","doc_2b5453384ed60b6e",
  ["blk_3bcd5a3fa117584e98b3"]),                     # MOT20 table: highest HOTA row
 ("这个基准一共包含多少段视频、多少帧、多少条指代表达式？","doc_3c9458961a9960ef",
  ["blk_402d10bfdc0c81bf191e"]),                      # prose stating 121 / 38573 / 42118
 ("卡尔曼滤波的状态向量选哪几个量效果最好？","doc_fc01521f4d4724ba",
  ["blk_695e8777c27668811f10"]),                      # Table: Kalman state vectors
 ("消融实验说明哪个模块贡献最大？","doc_2b5453384ed60b6e",
  ["blk_945ed108921316f5b119"]),                      # "Component Ablation."
 ("目标外观特征多长时间更新一次比较合适？","doc_fc01521f4d4724ba",
  ["blk_74970faf1fda1da353a5"]),                      # Table: appearance feature update
 ("训练集和验证集是怎么划分的，有什么问题？","doc_fc01521f4d4724ba",
  ["blk_1b657f6865df1ac8392f","blk_899455f33f79e6e25788"]),
 ("遮挡情况下轨迹怎么恢复？","doc_2b5453384ed60b6e",
  ["blk_e587809553450124583b"]),                      # OCR: re-associating lost tracks
 ("跨域场景下模型的效果怎么评估？","doc_3c9458961a9960ef",
  ["blk_39ef2bb7f9b5a3ef92fa"]),                      # Evaluation protocols (4 modes)
]

MODES=[('bm25','bm25',False),('dense','dense',False),
       ('hybrid','hybrid',True),('hybrid_norw','hybrid',False)]
cnt=docpack.Counter(docpack.DEFAULT_TOKENIZER)
rows=[]
for q,doc,gold in CASES:
    rec={}
    for name,mode,rw in MODES:
        p=docpack.build_pack(C,q,8000,cnt,docs=[doc],retrieval=mode,rewrite=rw)
        ids=[i.block.block_id for i in p.items]
        hit=sum(1 for g in gold if g in ids)
        rank=min((ids.index(g)+1 for g in gold if g in ids),default=None)
        rec[name]={'hit':hit,'of':len(gold),'rank':rank}
    rows.append({'q':q,'gold':gold,'modes':rec})
    print(f"{q[:22]:24s} "+"  ".join(f"{m}:{rec[m]['hit']}/{rec[m]['of']}@{rec[m]['rank']}" for m in rec),flush=True)
json.dump(rows,open('/home/user/agent/DSH/workspace/docpack/out/ab_zh_final.json','w'),
          ensure_ascii=False,indent=2)
print()
for name,_,_ in MODES:
    full=sum(1 for r in rows if r['modes'][name]['hit']==r['modes'][name]['of'])
    ranks=sorted(r['modes'][name]['rank'] for r in rows if r['modes'][name]['rank'])
    print(f"{name:12s} all-gold={full}/{len(rows)} median-rank={ranks[len(ranks)//2] if ranks else '-'}")

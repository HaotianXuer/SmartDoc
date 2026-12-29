"""Hard mode: questions in Chinese with NO Latin tokens at all.

BM25 has literally nothing to match; this isolates pure cross-lingual recall.
"""
import json,sys
sys.path.insert(0,'/home/user/agent/DSH/workspace/docpack')
import docpack
from pathlib import Path
C=Path('/home/user/agent/DSH/workspace/paperweave-trial')
CASES=[
 ("多目标跟踪里，哪个方法在拥挤场景表现最好？",'doc_2b5453384ed60b6e',['blk_3bcd5a3fa117584e98b3']),
 ("这个基准一共包含多少段视频和多少个标注框？",'doc_3c9458961a9960ef',['blk_402d10bfdc8c81bf191e','blk_402d10bfdc0c81bf191e']),
 ("卡尔曼滤波的状态向量选哪几个量效果最好？",'doc_fc01521f4d4724ba',['blk_695e8777c27668811f10']),
 ("消融实验说明哪个模块贡献最大？",'doc_2b5453384ed60b6e',['blk_945ed108921316f5b119']),
 ("目标外观特征多长时间更新一次比较合适？",'doc_fc01521f4d4724ba',['blk_74970faf1fda1da353a5']),
 ("训练集和验证集是怎么划分的，有什么问题？",'doc_fc01521f4d4724ba',['blk_1b657f6865df1ac8392f','blk_899455f33f79e6e25788']),
 ("遮挡情况下轨迹怎么恢复？",'doc_2b5453384ed60b6e',['blk_a41ec10f26f239d477dd']),
 ("跨域场景下模型的适应性怎么评估？",'doc_3c9458961a9960ef',['blk_129ef220637019f518f9']),
]
cnt=docpack.Counter(docpack.DEFAULT_TOKENIZER); rows=[]
for q,doc,gold in CASES:
    rec={}
    for mode in ('bm25','dense','hybrid'):
        p=docpack.build_pack(C,q,8000,cnt,docs=[doc],retrieval=mode)
        ids=[i.block.block_id for i in p.items]
        hit=sum(1 for g in gold if g in ids)
        rank=min((ids.index(g)+1 for g in gold if g in ids),default=None)
        rec[mode]={'hit':hit,'of':len(gold),'rank':rank}
    rows.append({'q':q,'gold':gold,'modes':rec})
    print(f"{q[:20]:22s} "+"  ".join(f"{m}:{rec[m]['hit']}/{rec[m]['of']}@{rec[m]['rank']}" for m in rec),flush=True)
json.dump(rows,open('/home/user/agent/DSH/workspace/docpack/out/ab_zh_only.json','w'),ensure_ascii=False,indent=2)
print()
for m in ('bm25','dense','hybrid'):
    full=sum(1 for r in rows if r['modes'][m]['hit']==r['modes'][m]['of'])
    print(f"{m:7s} all-gold={full}/{len(rows)}")

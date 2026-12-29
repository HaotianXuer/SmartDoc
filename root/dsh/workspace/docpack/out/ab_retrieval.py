import json, sys, urllib.request, re
sys.path.insert(0,'/home/user/agent/DSH/workspace/docpack')
import docpack
from pathlib import Path

CORPUS=Path('/home/user/agent/DSH/workspace/paperweave-trial')

def ask(prompt, max_tokens=900):
    req=urllib.request.Request('http://127.0.0.1:8005/v1/chat/completions',
        data=json.dumps({"model":"Qwen3.5-35B-A3B","messages":[{"role":"user","content":prompt}],
                         "max_tokens":max_tokens,"temperature":0,
                         "chat_template_kwargs":{"enable_thinking":False}}).encode(),
        headers={'Content-Type':'application/json','Authorization':'Bearer REPLACE_MODEL_KEY'})
    with urllib.request.urlopen(req, timeout=600) as r:
        d=json.load(r); c=d['choices'][0]
        return c['message']['content'].strip(), c.get('finish_reason')

CASES=[
 ("中文问英文表：MOT20 上各 tracker 的 HOTA 和 MOTA 分别是多少？", ['doc_2b5453384ed60b6e'], ['62.1','75.5']),
 ("中文问英文表：DanceTrack 数据集一共多少段视频，划分比例如何？", ['doc_fc01521f4d4724ba'], ['100']),
 ("中文问英文消融：消融实验里 ORU 和 OCM 分别带来多少提升？", ['doc_2b5453384ed60b6e'], ['2.2','0.9']),
 ("口语化中文：这文章说它比 SORT 强在哪，MOT20 高了几个点？", ['doc_fc01521f4d4724ba'], ['66.40','68.58']),
]
rows=[]
for q, docs, needles in CASES:
    for mode in ('bm25','hybrid'):
        counter=docpack.Counter(docpack.DEFAULT_TOKENIZER)
        pack=docpack.build_pack(CORPUS,q,8000,counter,docs=docs,retrieval=mode)
        prompt=("根据下面的论文原文片段回答问题。给出具体数值并注明表和页码；原文没有的就说没有。\n\n"
                f"问题：{q}\n\n=== 原文 ===\n{pack.text}")
        ans,fin=ask(prompt)
        hits=[n for n in needles if n in ans.replace(',','')]
        rows.append({"q":q[:26],"mode":mode,"tokens":counter(pack.text),"blocks":len(pack.items),
                     "needles_expected":needles,"needles_found":hits,"ok":len(hits)==len(needles),
                     "finish":fin,"answer":ans[:400]})
        print(f"{mode:6s} {q[:22]:22s} blocks={len(pack.items):3d} found={hits}/{needles} {fin}",flush=True)
json.dump(rows,open('/home/user/agent/DSH/workspace/docpack/out/ab_retrieval.json','w'),ensure_ascii=False,indent=2)
print()
print(f"bm25 ok={sum(1 for r in rows if r['mode']=='bm25' and r['ok'])}/4  hybrid ok={sum(1 for r in rows if r['mode']=='hybrid' and r['ok'])}/4")

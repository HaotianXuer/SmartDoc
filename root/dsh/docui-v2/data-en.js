/* =========================================================================
   data-en.js — 四份示例文档的英文版（结构与 data.js 完全一致，仅翻译可读字段）
   结构键（domain / type / cov / 页码 / 元素 id）保持不变，供样式与高亮复用
   ========================================================================= */

const DOCS_EN = {

/* ============================ 1. Paper ============================ */
paper: {
  key:'paper', domain:'论文', domainCls:'paper', name:'Structure-Aware Retrieval for Long Documents.pdf',
  short:'Paper', kind:'PDF', pages:24, size:'1.8 MB',
  parse:{elements:1286, entities:14, relations:17, strategy:'sections / formulas / figures / references'},
  toc:[['Abstract',1],['3 Method',6],['4 Experiments',12],['5 Conclusion',21]],
  html:`
<div class="pg cover" data-p="1"><div class="stamp">PREPRINT · SAMPLE</div>
 <div class="ct" style="font-size:16px;margin-top:24px">Structure-Aware Retrieval<br>for Long Documents</div>
 <div class="ct2" style="font-size:11px;margin:14px 0 40px">A lightweight agentic method</div>
 <div class="cm">(author information omitted)</div>
 <div style="text-align:left;margin-top:36px;font-size:10.5px;line-height:1.9">
  <b>Abstract</b><br><span class="blk" id="b-abs">Long-document QA suffers from two problems: answers are hard to <i>locate</i>, and citations cannot be <i>verified</i>. We propose a structure-aware retrieval agent that first parses the document into a tree-of-blocks carrying page numbers and bounding boxes, then orchestrates retrieval, page reading, table extraction and verification. On MMLongBench-Doc it reaches 74.1% accuracy and 92.3% citation recall.</span><br>
  <b style="margin-top:10px;display:block">Keywords</b>　long-document QA　structured parsing　document agents　citation verification</div>
 <div class="pf">1</div></div>
<div class="plabel">Page 1</div><div class="gap">··· pages 2–5 ···</div>

<div class="pg" data-p="6"><div class="ph">3　Method</div>
 <h5>3.1　Structured parsing</h5>
 <p class="blk" id="b-m1">We first parse the PDF into a hierarchical structure tree; every node records its page and bounding box. Unlike fixed-window chunking, structured parsing never cuts a paragraph in half, and lets downstream tools read the source by <i>page + bbox</i> instead of fuzzy text matching.</p>
 <p class="blk" id="b-eq">For the k-th text block b<sub>k</sub>, the retrieval score combines lexical evidence with a structural prior:<br>
 　　S(b<sub>k</sub>) = α · BM25(q, b<sub>k</sub>) + (1 − α) · P(b<sub>k</sub>)　　(3-1)<br>
 where P(b<sub>k</sub>) is the structural prior — body blocks under a section heading and table blocks score higher — and α = 0.7.</p>
 <h5>3.2　Tool orchestration</h5>
 <p class="blk" id="b-m2">Each turn the agent picks a tool based on the current evidence state: search when evidence is thin, extract a table when one is hit, compute after obtaining numbers, and verify all citations at the end. Citations that fail verification are discarded and re-retrieved rather than emitted.</p>
 <div class="pf">6</div></div>
<div class="plabel">Page 6</div><div class="gap">··· pages 7–11 ···</div>

<div class="pg" data-p="12"><div class="ph">4　Experiments</div>
 <h5>4.1　Main results</h5>
 <div class="cap">Table 4-1　Results on MMLongBench-Doc</div>
 <table><tr><th>Method</th><th>Accuracy</th><th>Citation recall</th></tr>
  <tr class="blk" id="b-r1"><td>Fixed-window chunking + BM25</td><td>68.4</td><td>71.2</td></tr>
  <tr class="blk" id="b-r2"><td>Structured retrieval (no agent)</td><td>70.9</td><td>80.5</td></tr>
  <tr class="blk" id="b-r3"><td>Ours (structure + agent)</td><td>74.1</td><td>92.3</td></tr></table>
 <p class="blk" id="b-r4">Ablations show structured parsing contributes about 2.5 points, while verification lifts citation recall from 80.5% to 92.3%, mostly by removing citations of irrelevant passages.</p>
 <div class="pf">12</div></div>
<div class="plabel">Page 12</div><div class="gap">··· pages 13–20 ···</div>

<div class="pg" data-p="21"><div class="ph">5　Conclusion</div>
 <p class="blk" id="b-c1">At equal model size, adding <i>structure</i> and <i>verification</i> to the agent loop beats simply scaling the model. Limitations: structured parsing is sensitive to scan quality, and inference cost is not systematically evaluated.</p>
 <div class="pf">21</div></div>
<div class="plabel">Page 21</div><div class="gap">··· pages 22–24 ···</div>`,

  struct:[
    {lvl:0,name:'Abstract',type:'章',page:1,conf:99},
    {lvl:0,name:'1 Introduction',type:'章',page:1,conf:98},
    {lvl:0,name:'2 Related work',type:'章',page:3,conf:97},
    {lvl:1,name:'2.1 Long-document retrieval',type:'节',page:3,conf:95},
    {lvl:1,name:'2.2 Document agents',type:'节',page:4,conf:94},
    {lvl:0,name:'3 Method',type:'章',page:6,conf:98},
    {lvl:1,name:'3.1 Structured parsing',type:'节',page:6,conf:96},
    {lvl:1,name:'Eq. (3-1) retrieval score',type:'公式',page:6,conf:93},
    {lvl:1,name:'3.2 Tool orchestration',type:'节',page:6,conf:95},
    {lvl:1,name:'Table 3-1 tool inventory',type:'表',page:9,conf:91},
    {lvl:0,name:'4 Experiments',type:'章',page:12,conf:97},
    {lvl:1,name:'Table 4-1 main results',type:'表',page:12,conf:98},
    {lvl:1,name:'Figure 4-2 ablations',type:'图',page:15,conf:88},
    {lvl:0,name:'5 Conclusion',type:'章',page:21,conf:97},
    {lvl:0,name:'References',type:'章',page:22,conf:96}
  ],

  graph:{ nodes:[
    {id:'T',label:'Long-doc QA',type:'概念',desc:'The task studied in this paper',ext:true,occ:[{page:1,t:'b-abs',quote:'Long-document QA suffers from two problems: answers are hard to locate, and citations cannot be verified'}]},
    {id:'A',label:'Structured parsing',type:'方法',desc:'Parse into a tree with page numbers and bboxes',ext:true,occ:[{page:6,t:'b-m1',quote:'parse the PDF into a hierarchical structure tree; every node records its page and bounding box'},{page:6,t:'b-eq',quote:'structural prior P(b_k): body blocks under a heading and table blocks score higher'}]},
    {id:'B',label:'Block retrieval',type:'方法',desc:'Lexical score weighted with a structural prior',ext:true,occ:[{page:6,t:'b-eq',quote:'S(b_k) = α·BM25 + (1−α)·P(b_k), α = 0.7'}]},
    {id:'C',label:'Tool orchestration',type:'方法',desc:'Pick search / read / table / compute per state',ext:true,occ:[{page:6,t:'b-m2',quote:'Each turn the agent picks a tool based on the current evidence state'}]},
    {id:'D',label:'Citation verification',type:'方法',desc:'Failed citations are re-retrieved',ext:true,occ:[{page:6,t:'b-m2',quote:'Citations that fail verification are discarded and re-retrieved rather than emitted'}]},
    {id:'E',label:'MMLongBench-Doc',type:'数据集',desc:'Long-document QA benchmark',ext:true,occ:[{page:12,t:'b-r1',quote:'Table 4-1　Results on MMLongBench-Doc'}]},
    {id:'F',label:'74.1% accuracy',type:'指标',desc:'Main result',ext:true,occ:[{page:12,t:'b-r3',quote:'Ours (structure + agent)　74.1　92.3'}]},
    {id:'G',label:'92.3% citation recall',type:'指标',desc:'After verification',ext:true,occ:[{page:12,t:'b-r3',quote:'Ours (structure + agent)　74.1　92.3'}]},
    {id:'H',label:'Chunking baseline',type:'方法',desc:'68.4% accuracy',ext:true,occ:[{page:12,t:'b-r1',quote:'Fixed-window chunking + BM25　68.4　71.2'}]},
    {id:'I',label:'Parsing gain +2.5',type:'结论',desc:'Ablation attribution',ext:true,occ:[{page:12,t:'b-r4',quote:'structured parsing contributes about 2.5 points'}]},
    {id:'J',label:'“Structure beats scale”',type:'结论',desc:'Authors’ main claim',ext:true,occ:[{page:21,t:'b-c1',quote:'adding structure and verification to the agent loop beats simply scaling the model'}]},
    {id:'K',label:'Weak on scans',type:'局限',desc:'Self-reported limitation',ext:true,occ:[{page:21,t:'b-c1',quote:'structured parsing is sensitive to scan quality'}]},
    {id:'L',label:'Cost not evaluated',type:'局限',desc:'No cost analysis in the paper',ext:true,occ:[{page:21,t:'b-c1',quote:'inference cost is not systematically evaluated'}]},
    {id:'M',label:'Document-agent lineage',type:'概念',desc:'Inferred from related work',inf:true,occ:[{page:4,t:'b-m2',quote:'a synthesis of the related-work section, not a definition in the text'}]}
  ], edges:[
    {s:'T',t:'A',rel:'uses'},{s:'T',t:'C',rel:'uses'},
    {s:'A',t:'B',rel:'supplies bbox'},{s:'B',t:'C',rel:'candidates'},
    {s:'C',t:'D',rel:'invokes'},{s:'C',t:'E',rel:'evaluated on'},
    {s:'D',t:'G',rel:'raises'},{s:'A',t:'I',rel:'ablation'},
    {s:'B',t:'F',rel:'supports'},{s:'H',t:'F',rel:'compared with'},
    {s:'F',t:'J',rel:'supports'},{s:'K',t:'J',rel:'limits'},
    {s:'L',t:'J',rel:'limits'},{s:'M',t:'C',rel:'inherits'}
  ]},

  qa:[
  { id:'p1', kw:['dataset','benchmark','result','accuracy','recall','metric'], q:'Which dataset is used, and what are the main metrics?', hint:'Table lookup',
    text:'The paper evaluates on **MMLongBench-Doc**[[1]] with two metrics:\n\n• accuracy **74.1%**\n• citation recall **92.3%**[[2]]\n\nFor reference, the fixed-window baseline scores 68.4%, and structured retrieval without an agent scores 70.9%[[3]].',
    cites:{1:{page:12,t:'b-r1',loc:'Table 4-1 caption',quote:'Table 4-1　Results on MMLongBench-Doc',bbox:[64,110,531,130],score:100},
           2:{page:12,t:'b-r3',loc:'Table 4-1, row 3',quote:'Ours (structure + agent)　74.1　92.3',bbox:[64,196,531,215],score:100},
           3:{page:12,t:'b-r1',loc:'Table 4-1, row 1',quote:'Fixed-window chunking + BM25　68.4　71.2',bbox:[64,158,531,177],score:100}},
    trace:[['search','bm25s + jieba','query="dataset metric accuracy" → p12 (0.94)',71],
           ['read_page','PyMuPDF','page=12 → 1,102 words, Table 4-1',38],
           ['extract_table','pdfplumber','Table 4-1 → 4×3',96],
           ['verify','rapidfuzz','3 citations matched verbatim → 3/3',16]], secs:'1.7s'},

  { id:'p2', kw:['baseline','gain','ablation','improve','why'], q:'How much does it improve over the baseline, and where does the gain come from?', hint:'Computation + attribution',
    text:'The method improves **5.7 points** over the baseline[[c1]] (68.4% → 74.1%).\n\nThe authors attribute the gain to two parts: structured parsing contributes about **2.5 points**[[1]], and verification lifts citation recall from 80.5% to 92.3%, mostly removing citations of irrelevant passages[[2]].',
    cites:{1:{page:12,t:'b-r4',loc:'§4.1 ablation',quote:'structured parsing contributes about 2.5 points',bbox:[64,240,531,278],score:100},
           2:{page:12,t:'b-r4',loc:'§4.1 ablation',quote:'verification lifts citation recall from 80.5% to 92.3%',bbox:[64,240,531,278],score:100},
           c1:{calc:'74.1 − 68.4',res:'5.7 points',from:'Table 4-1'}},
    trace:[['search','bm25s + jieba','query="baseline gain ablation" → p12 (0.91)',64],
           ['read_page','PyMuPDF','page=12 → ablation paragraph',22],
           ['calculate','numexpr','74.1-68.4 = 5.7',2],
           ['verify','rapidfuzz','2 citations matched → 2/2',14]], secs:'1.4s'},

  { id:'p3', kw:['memory','gpu','cost','latency','throughput','inference cost'], q:'Does the paper report GPU memory or inference cost?', hint:'not in the paper · demo refusal',
    text:'**The paper does not report GPU memory or inference cost.**\n\nI searched for "memory", "GPU", "latency", "throughput" and "cost"; no such figures appear in the body or tables. The conclusion explicitly states that inference cost is not systematically evaluated[[1]].\n\nFor cost figures you would need the authors’ supplementary material or your own reproduction.',
    notFound:true,
    cites:{1:{page:21,t:'b-c1',loc:'§5 Conclusion',quote:'inference cost is not systematically evaluated',bbox:[64,120,531,160],score:100}},
    trace:[['search','bm25s + jieba','query="memory GPU inference cost latency" → 0 above threshold 0.35',83],
           ['search','Qwen3-Embedding-0.6B','semantic top-5 max similarity 0.31 → irrelevant',151],
           ['get_outline','PyMuPDF get_toc()','15 nodes, no "setup" or "cost" section',8],
           ['verify','rule','only one negative statement → answer "not found"',1]], secs:'1.3s'}
  ],

  report:{
    title:'Literature review draft', tag:'Paper template',
    desc:'Structured as background — prior methods — this method — results — limitations. Every paragraph cites the source; sections without evidence are flagged.',
    outline:['Background and problem','Prior methods and their limits','The proposed method','Experiments and main findings','Limitations and future work'],
    sections:[
      {title:'Background and problem',
       cov:'ok', note:'Every sentence here is grounded in the abstract.',
       body:'Long-document QA has long suffered from two problems: answers are hard to **locate**, and citations cannot be **verified**[[1]]. The paper takes these as its research questions and proposes an agent built on structured parsing and tool orchestration.',
       cites:{1:{page:1,t:'b-abs',loc:'Abstract',quote:'answers are hard to locate, and citations cannot be verified',bbox:[64,300,531,380],score:100}}},
      {title:'Prior methods and their limits',
       cov:'part', note:'The source only describes baselines qualitatively; the second half of this paragraph is a synthesis.',
       body:'The common approach chunks the document into fixed windows and retrieves with lexical or vector search. It is simple to build, but **chunking truncates paragraphs and tables**, so retrieved fragments often cannot answer questions like "what is this number"[[1]].',
       cites:{1:{page:6,t:'b-m1',loc:'§3.1',quote:'Unlike fixed-window chunking, structured parsing never cuts a paragraph in half',bbox:[64,150,531,200],score:96}}},
      {title:'The proposed method',
       cov:'ok', note:'Method description and formula both come from §3.',
       body:'The method has two layers. The lower layer parses the PDF into a tree whose nodes carry page and bbox, so tools can read the source by **page + bbox**[[1]]; the upper layer orchestrates retrieval, page reading, table extraction and computation according to the evidence state, with a structural prior in the retrieval score[[2]].',
       cites:{1:{page:6,t:'b-m1',loc:'§3.1',quote:'every node records its page and bounding box',bbox:[64,150,531,200],score:100},
              2:{page:6,t:'b-eq',loc:'Eq. (3-1)',quote:'S(b_k) = α·BM25(q, b_k) + (1−α)·P(b_k)',bbox:[64,210,531,262],score:100}}},
      {title:'Experiments and main findings',
       cov:'ok', note:'Numbers and attribution were both checked against the source.',
       body:'On MMLongBench-Doc the method reaches **74.1%** accuracy and **92.3%** citation recall, i.e. 5.7 and 21.1 points above the chunking baseline[[1]]. Ablations show parsing contributes about 2.5 points, while verification mainly removes citations of irrelevant passages[[2]].',
       cites:{1:{page:12,t:'b-r3',loc:'Table 4-1',quote:'Ours (structure + agent)　74.1　92.3',bbox:[64,196,531,215],score:100},
              2:{page:12,t:'b-r4',loc:'§4.1',quote:'verification lifts citation recall from 80.5% to 92.3%',bbox:[64,240,531,278],score:100}}},
      {title:'Limitations and future work',
       cov:'miss', note:'The paper only gives directional statements; the "suggested directions" here were written by the model and have **no support in the source**.',
       body:'The authors name two limitations: structured parsing is sensitive to scan quality, and **inference cost is not evaluated**[[1]]. For a confidential deployment, cost measurement and robustness on scans would need to be added — that part is an inference beyond this document.',
       cites:{1:{page:21,t:'b-c1',loc:'§5 Conclusion',quote:'sensitive to scan quality, and inference cost is not systematically evaluated',bbox:[64,120,531,160],score:100}}}
    ]
  }
},

/* ============================ 2. Textbook ============================ */
book: {
  key:'book', domain:'教科书', domainCls:'book', name:'Data Structures & Algorithms (3rd ed.) · Ch. 4 Trees and Binary Trees.pdf',
  short:'Textbook', kind:'PDF', pages:42, size:'3.1 MB',
  parse:{elements:864, entities:11, relations:13, strategy:'chapters / definitions / theorems / examples'},
  toc:[['4.1 Basics',1],['4.2 Binary trees',5],['4.3 Traversal',12],['Exercises',38]],
  html:`
<div class="pg" data-p="1"><div class="ph">Chapter 4　Trees and Binary Trees</div>
 <h4>Chapter 4　Trees and Binary Trees</h4>
 <h5>4.1　Basic concepts</h5>
 <p class="blk" id="k-def">A tree is a finite set of n (n ≥ 0) nodes. When n = 0 it is the empty tree; when n &gt; 0 there is exactly one root, and the remaining nodes are partitioned into disjoint subtrees.</p>
 <p class="blk" id="k-deg">The degree of a node is the number of subtrees it has. A node with degree 0 is a leaf. The maximum degree in a tree is the degree of the tree. The number of edges from the root to a node gives its level; the root is at level 1.</p>
 <p class="blk" id="k-depth">The depth of a tree is the largest level in it. A path is a sequence k₁, k₂, …, kₙ where each kᵢ is the parent of kᵢ₋₁.</p>
 <div class="pf">1</div></div>
<div class="plabel">Page 1</div><div class="gap">··· pages 2–4 ···</div>

<div class="pg" data-p="5"><div class="ph">4.2　Binary trees</div>
 <h5>4.2　Binary trees</h5>
 <p class="blk" id="k-bdef">Definition 4.1　A binary tree is a finite set of n nodes that is either empty, or consists of a root plus two disjoint binary trees called its left and right subtrees. Note: a binary tree is <i>not</i> a special case of a degree-2 tree — the left and right subtrees are not interchangeable.</p>
 <p class="blk" id="k-thm">Theorem 4.1　Level i of a binary tree contains at most 2<sup>i−1</sup> nodes (i ≥ 1). A binary tree of depth n contains at most 2<sup>n</sup> − 1 nodes.　　(4-2)</p>
 <p class="blk" id="k-attr">From Theorem 4.1: for any binary tree, if there are n₀ leaves and n₂ nodes of degree 2, then n₀ = n₂ + 1.</p>
 <p class="blk" id="k-full">Full binary tree: depth n with exactly 2ⁿ − 1 nodes. Complete binary tree: the first n−1 levels are full, and the nodes of level n fill the leftmost positions.</p>
 <div class="pf">5</div></div>
<div class="plabel">Page 5</div><div class="gap">··· pages 6–11 ···</div>

<div class="pg" data-p="12"><div class="ph">4.3　Traversal</div>
 <h5>4.3　Traversal</h5>
 <p class="blk" id="k-trav">Traversal visits every node exactly once in some order. By the moment the root is visited, we distinguish preorder, inorder and postorder; level-order traversal visits nodes level by level, left to right.</p>
 <p class="blk" id="k-rec">Recursive implementations rely on the call stack to backtrack: inorder traversal recurses left subtree — root — right subtree, in O(n) time, using O(depth) space. Traversal can also be written iteratively with an explicit stack.</p>
 <p class="blk" id="k-algo">Algorithm 4-3　Iterative inorder traversal: starting at the root, push nodes while following left pointers until null; pop and visit; then move to the popped node’s right subtree. Repeat until the stack is empty and the current node is null. The explicit stack mimics the recursion’s call stack.</p>
 <div class="pf">12</div></div>
<div class="plabel">Page 12</div><div class="gap">··· pages 13–41 ···</div>`,

  struct:[
    {lvl:0,name:'Chapter 4 Trees and Binary Trees',type:'章',page:1,conf:99},
    {lvl:1,name:'4.1 Basic concepts',type:'节',page:1,conf:98},
    {lvl:2,name:'Definition: tree',type:'定义',page:1,conf:97},
    {lvl:2,name:'Degree / level / depth',type:'定义',page:1,conf:96},
    {lvl:1,name:'4.2 Binary trees',type:'节',page:5,conf:98},
    {lvl:2,name:'Definition 4.1 binary tree',type:'定义',page:5,conf:98},
    {lvl:2,name:'Theorem 4.1 node bound',type:'定理',page:5,conf:97},
    {lvl:2,name:'Eq. (4-2)',type:'公式',page:5,conf:95},
    {lvl:2,name:'Full / complete binary tree',type:'定义',page:5,conf:97},
    {lvl:1,name:'4.3 Traversal',type:'节',page:12,conf:98},
    {lvl:2,name:'Algorithm 4-3 iterative inorder',type:'算法',page:12,conf:96},
    {lvl:1,name:'Exercises 4',type:'习题',page:38,conf:92},
    {lvl:2,name:'Example 4-3 level order',type:'例题',page:20,conf:87}
  ],

  graph:{ nodes:[
    {id:'A',label:'Tree',type:'概念',desc:'Base concept of the chapter',ext:true,occ:[{page:1,t:'k-def',quote:'A tree is a finite set of n nodes. When n = 0 it is the empty tree'}]},
    {id:'B',label:'Degree',type:'概念',desc:'Number of subtrees of a node',ext:true,occ:[{page:1,t:'k-deg',quote:'The degree of a node is the number of subtrees it has'}]},
    {id:'C',label:'Depth',type:'概念',desc:'Largest level in the tree',ext:true,occ:[{page:1,t:'k-depth',quote:'The depth of a tree is the largest level in it'}]},
    {id:'D',label:'Binary tree',type:'概念',desc:'Ordered left/right subtrees',ext:true,occ:[{page:5,t:'k-bdef',quote:'a binary tree is not a special case of a degree-2 tree — the subtrees are not interchangeable'}]},
    {id:'E',label:'Theorem 4.1 node bound',type:'定理',desc:'At most 2^(i−1) nodes at level i',ext:true,occ:[{page:5,t:'k-thm',quote:'Level i of a binary tree contains at most 2^(i−1) nodes (i ≥ 1)'}]},
    {id:'F',label:'Full binary tree',type:'概念',desc:'Depth n, exactly 2ⁿ−1 nodes',ext:true,occ:[{page:5,t:'k-full',quote:'Full binary tree: depth n with exactly 2ⁿ − 1 nodes'}]},
    {id:'G',label:'Complete binary tree',type:'概念',desc:'Last level filled left to right',ext:true,occ:[{page:5,t:'k-full',quote:'the nodes of level n fill the leftmost positions'}]},
    {id:'H',label:'Traversal',type:'方法',desc:'Visit every node exactly once',ext:true,occ:[{page:12,t:'k-trav',quote:'Traversal visits every node exactly once in some order'}]},
    {id:'I',label:'Recursion',type:'方法',desc:'Backtracking via the call stack',ext:true,occ:[{page:12,t:'k-rec',quote:'Recursive implementations rely on the call stack to backtrack'}]},
    {id:'J',label:'Stack',type:'数据结构',desc:'Iterative traversal uses an explicit stack',ext:true,occ:[{page:12,t:'k-algo',quote:'The explicit stack mimics the recursion’s call stack'}]},
    {id:'K',label:'Prerequisite: recursion',type:'概念',desc:'Inferred from the chapter',inf:true,occ:[{page:12,t:'k-rec',quote:'not stated as a prerequisite in the text; inferred from the implementation'}]}
  ], edges:[
    {s:'A',t:'B',rel:'has'},{s:'A',t:'C',rel:'has'},
    {s:'A',t:'D',rel:'specialises'},{s:'D',t:'E',rel:'property'},
    {s:'D',t:'F',rel:'specialises'},{s:'D',t:'G',rel:'specialises'},
    {s:'F',t:'G',rel:'contrasted'},{s:'D',t:'H',rel:'operation'},
    {s:'H',t:'I',rel:'may use'},{s:'I',t:'J',rel:'relies on'},
    {s:'H',t:'J',rel:'iterative uses'},{s:'K',t:'I',rel:'prerequisite'}
  ]},

  qa:[
  { id:'k1', kw:['level','nodes','many','max','most','2'], q:'At most how many nodes can level i of a binary tree hold?', hint:'Theorem lookup + formula',
    text:'By **Theorem 4.1**, level i of a binary tree holds at most **2^(i−1)** nodes (i ≥ 1)[[1]].\n\nIt follows that a binary tree of depth n holds at most **2ⁿ − 1** nodes[[2]].\n\nNote this is an upper bound: it assumes every level is full, and the actual count depends on the tree’s shape.',
    cites:{1:{page:5,t:'k-thm',loc:'Theorem 4.1',quote:'Level i of a binary tree contains at most 2^(i−1) nodes (i ≥ 1)',bbox:[64,150,531,190],score:100},
           2:{page:5,t:'k-thm',loc:'Eq. (4-2)',quote:'A binary tree of depth n contains at most 2^n − 1 nodes',bbox:[64,150,531,190],score:100}},
    trace:[['search','bm25s + jieba','query="level i at most nodes" → p5 (0.93)',68],
           ['read_page','PyMuPDF','page=5 → theorem and definitions',31],
           ['formula_check','PP-FormulaNet','Eq. (4-2) → LaTeX parsed consistently',44],
           ['verify','rapidfuzz','2 citations matched → 2/2',13]], secs:'1.5s'},

  { id:'k2', kw:['complete','full','difference','differ'], q:'What is the difference between a complete and a full binary tree?', hint:'Definition comparison',
    text:'Both definitions are on page 5. The difference is whether the **last level may be partially filled**:\n\n• **Full binary tree**: depth n with exactly 2ⁿ − 1 nodes — every level is full[[1]].\n• **Complete binary tree**: the first n−1 levels are full, and the last level’s nodes fill the **leftmost** positions, so it may be partial[[2]].\n\nSo every full binary tree is complete, but not the other way round.',
    cites:{1:{page:5,t:'k-full',loc:'§4.2 definitions',quote:'Full binary tree: depth n with exactly 2ⁿ − 1 nodes',bbox:[64,250,531,300],score:100},
           2:{page:5,t:'k-full',loc:'§4.2 definitions',quote:'the nodes of level n fill the leftmost positions',bbox:[64,250,531,300],score:100}},
    trace:[['search','bm25s + jieba','query="complete full binary tree" → p5 (0.95)',61],
           ['read_page','PyMuPDF','page=5 → two definitions',28],
           ['compare','rule + paragraph alignment','difference: whether the last level may be partial',12],
           ['verify','rapidfuzz','2 citations matched → 2/2',13]], secs:'1.4s'},

  { id:'k3', kw:['iterative','stack','inorder','algorithm','non-recursive'], q:'Which data structure does the iterative inorder traversal rely on?', hint:'Algorithm lookup',
    text:'A **stack**.\n\nAlgorithm 4-3 pushes nodes while following left pointers until null, pops and visits, then moves to the right subtree, repeating until both the stack and current node are exhausted[[1]].\n\nIn effect the explicit stack **mimics the recursion’s call stack**[[2]], so both versions run in O(n) time.',
    cites:{1:{page:12,t:'k-algo',loc:'Algorithm 4-3',quote:'push nodes while following left pointers until null; pop and visit',bbox:[64,200,531,250],score:100},
           2:{page:12,t:'k-algo',loc:'Algorithm 4-3 note',quote:'The explicit stack mimics the recursion’s call stack',bbox:[64,200,531,250],score:100}},
    trace:[['search','bm25s + jieba','query="inorder iterative stack" → p12 (0.96)',58],
           ['read_page','PyMuPDF','page=12 → Algorithm 4-3 and its note',26],
           ['verify','rapidfuzz','2 citations matched → 2/2',12]], secs:'1.2s'}
  ],

  report:{
    title:'Chapter study notes', tag:'Textbook template',
    desc:'Splits a chapter into key concepts — properties and theorems — method comparison — common mistakes. Useful as a pre-class or revision outline.',
    outline:['Key concepts','Properties and theorems','Traversal methods compared','Common mistakes'],
    sections:[
      {title:'Key concepts',
       cov:'ok', note:'All definitions can be checked verbatim on pages 1 and 5.',
       body:'The chapter starts from the definition of a tree: a finite set of n nodes; empty when n = 0, otherwise a unique root plus disjoint subtrees[[1]]. The degree of a node is its number of subtrees, nodes of degree 0 are leaves, and the largest level is the tree’s depth[[2]].\n\nBinary trees are the core topic: either empty, or a root with two subtrees called left and right, which **cannot be swapped**[[3]].',
       cites:{1:{page:1,t:'k-def',loc:'§4.1',quote:'A tree is a finite set of n nodes',bbox:[64,120,531,170],score:100},
              2:{page:1,t:'k-deg',loc:'§4.1',quote:'The degree of a node is the number of subtrees it has',bbox:[64,180,531,240],score:100},
              3:{page:5,t:'k-bdef',loc:'Definition 4.1',quote:'a binary tree is not a special case of a degree-2 tree — the subtrees are not interchangeable',bbox:[64,110,531,160],score:100}}},
      {title:'Properties and theorems',
       cov:'ok', note:'Both results come from the source.',
       body:'Theorem 4.1 gives two bounds: at most **2^(i−1)** nodes at level i, and at most **2ⁿ − 1** nodes in a tree of depth n[[1]].\n\nAnother useful relation links leaves and degree-2 nodes: **n₀ = n₂ + 1**[[2]].',
       cites:{1:{page:5,t:'k-thm',loc:'Theorem 4.1',quote:'Level i contains at most 2^(i−1) nodes',bbox:[64,150,531,190],score:100},
              2:{page:5,t:'k-attr',loc:'§4.2 corollary',quote:'if there are n₀ leaves and n₂ nodes of degree 2, then n₀ = n₂ + 1',bbox:[64,200,531,235],score:100}}},
      {title:'Traversal methods compared',
       cov:'part', note:'The source defines traversal orders and mentions recursion/iteration but does **not** tabulate a comparison; that is our synthesis.',
       body:'There are preorder, inorder, postorder and level-order traversal, differing in when the root is visited[[1]]. Recursive versions rely on the call stack; iterative ones use an explicit stack, as in the inorder algorithm[[2]].\n\n(Both run in O(n) time; space depends on tree height.)',
       cites:{1:{page:12,t:'k-trav',loc:'§4.3',quote:'we distinguish preorder, inorder and postorder',bbox:[64,110,531,150],score:100},
              2:{page:12,t:'k-algo',loc:'Algorithm 4-3',quote:'The explicit stack mimics the recursion’s call stack',bbox:[64,200,531,250],score:96}}},
      {title:'Common mistakes',
       cov:'miss', note:'The textbook has no "pitfalls" section; this paragraph is **inferred** from definitions — check with your instructor.',
       body:'The most common error is treating the left and right subtrees of a binary tree as interchangeable[[1]]; the second is confusing full and complete binary trees — only the former requires the last level to be full[[2]].',
       cites:{1:{page:5,t:'k-bdef',loc:'Definition 4.1',quote:'the left and right subtrees are not interchangeable',bbox:[64,110,531,160],score:100},
              2:{page:5,t:'k-full',loc:'§4.2',quote:'the nodes of level n fill the leftmost positions',bbox:[64,250,531,300],score:100}}}
    ]
  }
},

/* ============================ 3. Financial report ============================ */
fin: {
  key:'fin', domain:'金融财报', domainCls:'fin', name:'Xinglan Technology 2025 Annual Report.pdf',
  short:'Annual report', kind:'PDF', pages:58, size:'4.2 MB',
  parse:{elements:2140, entities:16, relations:21, strategy:'financial tables / metrics / periods'},
  toc:[['Key financials',12],['Risk factors',27],['R&D spending',45]],
  html:`
<div class="pg cover" data-p="1"><div class="stamp">INTERNAL · CONFIDENTIAL</div>
 <div class="ct">Xinglan Technology Co., Ltd.</div><div class="ct2">2025 Annual Report</div>
 <div class="cm">Ticker: 688999 (sample)　Short name: Xinglan Tech<br>March 2026</div></div>
<div class="plabel">Page 1</div><div class="gap">··· pages 2–11 ···</div>

<div class="pg" data-p="12"><div class="ph">Xinglan Technology · 2025 Annual Report</div>
 <h4>Section 2　Company profile and key financials</h4>
 <h5>VII. Key accounting data and financial indicators</h5>
 <p>(a) Key accounting data</p>
 <div class="cap">Table 2-1　Key accounting data　　(RMB 100 million)</div>
 <table><tr><th>Item</th><th>2025</th><th>2024</th></tr>
  <tr class="blk" id="f-rev"><td>Operating revenue</td><td>12.34</td><td>11.37</td></tr>
  <tr class="blk" id="f-np"><td>Net profit attributable to shareholders</td><td>1.86</td><td>1.62</td></tr>
  <tr class="blk" id="f-cf"><td>Net cash flow from operations</td><td>2.05</td><td>1.73</td></tr>
  <tr class="blk"><td>Net assets attributable to shareholders</td><td>18.92</td><td>17.10</td></tr></table>
 <p class="blk" id="f-p12">Revenue grew steadily, driven mainly by continued expansion of private-deployment projects in financial services and energy, together with subscription revenue from the document-intelligence product line.</p>
 <div class="pf">12</div></div>
<div class="plabel">Page 12</div><div class="gap">··· pages 13–26 ···</div>

<div class="pg" data-p="27"><div class="ph">Xinglan Technology · 2025 Annual Report</div>
 <h4>Section 3　Management discussion and analysis</h4>
 <h5>IV. Risk factors</h5>
 <p class="blk" id="f-r1">(1) Technology iteration risk: foundation models evolve quickly. If the company fails to track model progress or misjudges R&D direction, product competitiveness could decline.</p>
 <p class="blk" id="f-r2">(2) Customer concentration risk: the top five customers accounted for 41.2% of revenue in the reporting period. Any adverse change in their business or purchasing would affect results.</p>
 <p class="blk" id="f-r3">(3) Receivables risk: accounts receivable were RMB 387 million, 28.6% of current assets. Delayed payment could increase bad-debt losses.</p>
 <p class="blk" id="f-r4">(4) Data security and compliance risk: private-deployment projects involve sensitive customer data. A breach could lead to regulatory penalties and reputational damage.</p>
 <div class="pf">27</div></div>
<div class="plabel">Page 27</div><div class="gap">··· pages 28–44 ···</div>

<div class="pg" data-p="45"><div class="ph">Xinglan Technology · 2025 Annual Report</div>
 <h5>V. R&D investment</h5>
 <div class="cap">Table 5-3　R&D investment</div>
 <table><tr><th>Item</th><th>2025</th><th>2024</th></tr>
  <tr class="blk" id="f-rd"><td>R&D spending (RMB 100m)</td><td>1.48</td><td>1.21</td></tr>
  <tr class="blk" id="f-rdp"><td>R&D headcount</td><td>412</td><td>365</td></tr>
  <tr class="blk"><td>R&D staff as % of total headcount</td><td>46.3%</td><td>43.8%</td></tr></table>
 <p class="blk" id="f-rdt">R&D spending went into the document-understanding engine, the multimodal layout model and the private-deployment platform. All R&D spending was expensed.</p>
 <div class="pf">45</div></div>
<div class="plabel">Page 45</div><div class="gap">··· pages 46–58 ···</div>`,

  struct:[
    {lvl:0,name:'Section 1 Definitions and profile',type:'章',page:1,conf:98},
    {lvl:0,name:'Section 2 Key financials',type:'章',page:12,conf:99},
    {lvl:1,name:'Table 2-1 key accounting data',type:'表',page:12,conf:99},
    {lvl:1,name:'Table 2-2 key indicators',type:'表',page:13,conf:97},
    {lvl:0,name:'Section 3 MD&A',type:'章',page:27,conf:98},
    {lvl:1,name:'IV. Risk factors',type:'节',page:27,conf:97},
    {lvl:2,name:'Technology iteration risk',type:'条款',page:27,conf:96},
    {lvl:2,name:'Customer concentration risk',type:'条款',page:27,conf:96},
    {lvl:2,name:'Receivables risk',type:'条款',page:27,conf:95},
    {lvl:2,name:'Data security risk',type:'条款',page:27,conf:95},
    {lvl:1,name:'V. R&D investment',type:'节',page:45,conf:96},
    {lvl:2,name:'Table 5-3 R&D investment',type:'表',page:45,conf:98},
    {lvl:0,name:'Section 4 Corporate governance',type:'章',page:30,conf:88},
    {lvl:0,name:'Section 10 Financial statements',type:'章',page:48,conf:94}
  ],

  graph:{ nodes:[
    {id:'A',label:'Xinglan Tech',type:'机构',desc:'Reporting entity',ext:true,occ:[{page:1,t:'f-p12',quote:'Xinglan Technology Co., Ltd. 2025 Annual Report'}]},
    {id:'B',label:'Revenue 1.234bn',type:'指标',desc:'2025',ext:true,occ:[{page:12,t:'f-rev',quote:'Operating revenue　12.34　11.37'}]},
    {id:'C',label:'Net profit 186m',type:'指标',desc:'Attributable to shareholders',ext:true,occ:[{page:12,t:'f-np',quote:'Net profit attributable to shareholders　1.86　1.62'}]},
    {id:'D',label:'Revenue +8.53% YoY',type:'结论',desc:'Computed from two years',inf:true,occ:[{page:12,t:'f-rev',quote:'12.34 and 11.37; (this year − last year) / last year'}]},
    {id:'E',label:'R&D 148m',type:'指标',desc:'Fully expensed',ext:true,occ:[{page:45,t:'f-rd',quote:'R&D spending (RMB 100m)　1.48　1.21'},{page:45,t:'f-rdt',quote:'All R&D spending was expensed'}]},
    {id:'F',label:'R&D intensity 11.99%',type:'结论',desc:'R&D ÷ revenue',inf:true,occ:[{page:45,t:'f-rd',quote:'1.48 ÷ 12.34 = 11.99%'}]},
    {id:'G',label:'R&D staff 412',type:'指标',desc:'46.3% of headcount',ext:true,occ:[{page:45,t:'f-rdp',quote:'R&D headcount　412　365'}]},
    {id:'H',label:'Top-5 customers 41.2%',type:'指标',desc:'Customer concentration',ext:true,occ:[{page:27,t:'f-r2',quote:'the top five customers accounted for 41.2% of revenue'}]},
    {id:'I',label:'Receivables 387m',type:'指标',desc:'28.6% of current assets',ext:true,occ:[{page:27,t:'f-r3',quote:'accounts receivable were RMB 387 million, 28.6% of current assets'}]},
    {id:'J',label:'Customer concentration risk',type:'风险',desc:'Could affect results',ext:true,occ:[{page:27,t:'f-r2',quote:'Any adverse change in their business or purchasing would affect results'}]},
    {id:'K',label:'Receivables risk',type:'风险',desc:'Could raise bad-debt losses',ext:true,occ:[{page:27,t:'f-r3',quote:'Delayed payment could increase bad-debt losses'}]},
    {id:'L',label:'Technology iteration risk',type:'风险',desc:'Model tracking speed',ext:true,occ:[{page:27,t:'f-r1',quote:'product competitiveness could decline'}]},
    {id:'M',label:'Data security risk',type:'风险',desc:'Private deployment touches sensitive data',ext:true,occ:[{page:27,t:'f-r4',quote:'A breach could lead to regulatory penalties and reputational damage'}]},
    {id:'N',label:'Private deployment',type:'业务',desc:'Main growth driver',ext:true,occ:[{page:12,t:'f-p12',quote:'driven mainly by continued expansion of private-deployment projects'}]},
    {id:'O',label:'Gross margin',type:'指标',desc:'Not disclosed in this excerpt',inf:true,occ:[{page:12,t:'f-p12',quote:'the demo document has no income statement, so it cannot be computed'}]}
  ], edges:[
    {s:'A',t:'B',rel:'discloses'},{s:'A',t:'C',rel:'discloses'},
    {s:'A',t:'E',rel:'invests'},{s:'A',t:'G',rel:'employs'},
    {s:'B',t:'D',rel:'computes'},{s:'B',t:'F',rel:'denominator'},
    {s:'E',t:'F',rel:'numerator'},{s:'H',t:'J',rel:'composes'},
    {s:'I',t:'K',rel:'composes'},{s:'L',t:'A',rel:'affects'},
    {s:'M',t:'N',rel:'relates to'},{s:'N',t:'B',rel:'drives'},
    {s:'O',t:'B',rel:'missing'}
  ]},

  qa:[
  { id:'f1', kw:['industry','peer','average','comparable','peers'], q:'Is R&D spending high compared with the industry average?', hint:'needs outside data · demo of web toggle',
    offline:{
      text:'This needs **industry data outside the document**. We are offline, so I can only answer the part that comes from the document:\n\nR&D spending was 148 million[[1]] against revenue of 1.234 billion[[2]], i.e. **11.99%** of revenue[[c1]].\n\nTo compare with the industry, turn on the “Web” switch next to the input. Only question keywords are sent — **never document content**.',
      askNet:true,
      cites:{1:{page:45,t:'f-rd',loc:'Table 5-3, row 1',quote:'R&D spending (RMB 100m)　1.48　1.21',bbox:[64,152,531,171],score:100},
             2:{page:12,t:'f-rev',loc:'Table 2-1, row 1',quote:'Operating revenue　12.34　11.37',bbox:[64,214,531,233],score:100},
             c1:{calc:'1.48 ÷ 12.34',res:'11.99%',from:'[1] [2]'}},
      trace:[['search','bm25s + jieba','query="R&D revenue" → p45 (0.88), p12 (0.71)',92],
             ['read_page','PyMuPDF','page=45, page=12',58],
             ['extract_table','pdfplumber','Table 5-3 → 3×3; Table 2-1 → 5×3',141],
             ['calculate','numexpr','1.48/12.34 = 0.1199',2],
             ['route','harness router','external data needed, but offline → no outbound request',1],
             ['verify','rapidfuzz','2 citations matched → 2/2',17]], secs:'1.9s'},
    online:{
      text:'R&D spending is **11.99%** of revenue[[c1]] (148 million[[1]] against 1.234 billion[[2]]).\n\nFrom the web: the median R&D intensity of listed software and IT-services companies is about **9.6%**[[w1]]. On that basis the company is about **2.4 points** higher[[c2]], i.e. above the industry middle.\n\n⚠ Industry figures come from the web and may use a different definition (median vs mean, sample scope). Treat them as a reference only.',
      cites:{1:{page:45,t:'f-rd',loc:'Table 5-3, row 1',quote:'R&D spending (RMB 100m)　1.48　1.21',bbox:[64,152,531,171],score:100},
             2:{page:12,t:'f-rev',loc:'Table 2-1, row 1',quote:'Operating revenue　12.34　11.37',bbox:[64,214,531,233],score:100},
             w1:{web:true,title:'Sample industry report (demo data)',url:'https://example.com/industry-rd-2025',quote:'Median R&D intensity of listed software and IT-services companies in 2025 was 9.6%.'},
             c1:{calc:'1.48 ÷ 12.34',res:'11.99%',from:'[1] [2]'},
             c2:{calc:'11.99% − 9.6%',res:'2.39 points',from:'[c1] [W1]'}},
      audit:{dest:'search.example.com',payload:'software industry listed company R&D intensity 2025'},
      trace:[['search','bm25s + jieba','query="R&D revenue" → p45 (0.88), p12 (0.71)',92],
             ['extract_table','pdfplumber','Table 5-3 → 3×3; Table 2-1 → 5×3',141],
             ['web_search','web · authorised','sent: "software industry listed company R&D intensity 2025"\nno document content → 5 results',820,true],
             ['calculate','numexpr','1.48/12.34 = 0.1199; 11.99-9.6 = 2.39',3],
             ['verify','rapidfuzz','document citations 2/2; web source cannot be verified verbatim → flagged',21]], secs:'3.2s'}},

  { id:'f2', kw:['revenue','growth','yoy','sales','top line'], q:'What was 2025 revenue, and how much did it grow?', hint:'Table lookup + computation',
    text:'2025 revenue was **1.234 billion**, against 1.137 billion in 2024[[1]].\nComputed from the two years, growth was **8.53%**[[c1]].\n\nNet profit attributable to shareholders was 186 million[[2]]. The report attributes growth mainly to private-deployment projects in financial services and energy[[3]].',
    cites:{1:{page:12,t:'f-rev',loc:'Table 2-1, row 1',quote:'Operating revenue　12.34　11.37',bbox:[64,214,531,233],score:100},
           2:{page:12,t:'f-np',loc:'Table 2-1, row 2',quote:'Net profit attributable to shareholders　1.86　1.62',bbox:[64,233,531,252],score:100},
           3:{page:12,t:'f-p12',loc:'note after Table 2-1',quote:'driven mainly by continued expansion of private-deployment projects',bbox:[64,296,531,334],score:100},
           c1:{calc:'(12.34 − 11.37) ÷ 11.37',res:'8.53%',from:'[1]'}},
    trace:[['search','bm25s + jieba','query="revenue growth 2025" → p12 (0.92)',86],
           ['read_page','PyMuPDF','page=12 → 1,284 words, Table 2-1',41],
           ['extract_table','pdfplumber','Table 2-1 → 5×3',132],
           ['calculate','numexpr','(12.34-11.37)/11.37 = 0.0853',3],
           ['verify','rapidfuzz','3 citations matched → 3/3',18]], secs:'2.1s'},

  { id:'f3', kw:['risk','risks','exposure'], q:'What are the main risks the company faces?', hint:'paragraph location',
    text:'Page 27 of the annual report lists four risk categories:\n\n1. **Technology iteration risk**: failing to track foundation models could erode competitiveness[[1]].\n2. **Customer concentration**: the top five customers account for **41.2%** of revenue[[2]].\n3. **Receivables**: RMB **387 million**, 28.6% of current assets[[3]].\n4. **Data security and compliance**: private deployment touches sensitive customer data[[4]].\n\nItems 2 and 3 have quantified exposure and deserve priority attention.',
    cites:{1:{page:27,t:'f-r1',loc:'§3 IV (1)',quote:'product competitiveness could decline',bbox:[64,128,531,166],score:100},
           2:{page:27,t:'f-r2',loc:'§3 IV (2)',quote:'the top five customers accounted for 41.2% of revenue',bbox:[64,168,531,206],score:100},
           3:{page:27,t:'f-r3',loc:'§3 IV (3)',quote:'accounts receivable were RMB 387 million, 28.6% of current assets',bbox:[64,208,531,246],score:100},
           4:{page:27,t:'f-r4',loc:'§3 IV (4)',quote:'A breach could lead to regulatory penalties and reputational damage',bbox:[64,248,531,286],score:96}},
    trace:[['get_outline','PyMuPDF get_toc()','hit "IV. Risk factors" → page 27',9],
           ['read_page','PyMuPDF','page=27 → 4 paragraphs',36],
           ['note','evidence notebook · SQLite','recorded 4 risks with positions',4],
           ['verify','rapidfuzz','4 citations matched → 4/4 (min 96)',22]], secs:'1.6s'},

  { id:'f4', kw:['ceo','salary','compensation','pay','executive'], q:'What is the CEO’s salary?', hint:'not in the document · demo refusal',
    text:'**Not found in the document — CEO compensation is not covered.**\n\nI searched all 58 pages for "salary", "compensation", "remuneration" and "senior management"; nothing usable came back, and the table of contents has no "directors, supervisors and senior management" section. This looks like an abridged annual report.\n\nRather than mislead you, I will not estimate a figure.',
    notFound:true, cites:{},
    trace:[['search','bm25s + jieba','query="CEO salary compensation remuneration" → 0 above threshold 0.35',88],
           ['search','Qwen3-Embedding-0.6B','semantic top-5 max similarity 0.29 → irrelevant',164],
           ['get_outline','PyMuPDF get_toc()','11 sections, none on directors and senior management',9],
           ['verify','rule','no citable evidence → answer "not found", no number generated',1]], secs:'1.4s'}
  ],

  report:{
    title:'Financial analysis report', tag:'Financial template',
    desc:'Structured as business overview — profitability — R&D — key risks. Every number carries a page citation; metrics that cannot be computed are flagged.',
    outline:['Business overview','Profitability','R&D investment','Key risks and watch items'],
    sections:[
      {title:'Business overview',
       cov:'ok', note:'Revenue and profit come from Table 2-1; growth is computed.',
       body:'In 2025 the company reported revenue of **1.234 billion**, up **8.53%**, and net profit of **186 million**[[1]]. Operating cash flow of 205 million exceeded net profit, indicating good cash conversion[[2]].\n\nGrowth came mainly from private-deployment projects in financial services and energy[[3]].',
       cites:{1:{page:12,t:'f-rev',loc:'Table 2-1',quote:'Operating revenue　12.34　11.37',bbox:[64,214,531,233],score:100},
              2:{page:12,t:'f-cf',loc:'Table 2-1',quote:'Net cash flow from operations　2.05　1.73',bbox:[64,252,531,271],score:100},
              3:{page:12,t:'f-p12',loc:'§2 VII(a)',quote:'driven mainly by continued expansion of private-deployment projects',bbox:[64,296,531,334],score:100}}},
      {title:'Profitability',
       cov:'part', note:'Gross margin would need the income statement, which **this excerpt does not include**.',
       body:'Using net profit over revenue, the net margin is about **15.1%**[[c1]] (186 ÷ 1,234)[[1]]. Gross margin cannot be computed because the demo document only excerpts key financials and has no income statement.',
       cites:{1:{page:12,t:'f-np',loc:'Table 2-1',quote:'Net profit attributable to shareholders　1.86　1.62',bbox:[64,233,531,252],score:100},
              c1:{calc:'1.86 ÷ 12.34',res:'15.1%',from:'[1]'}}},
      {title:'R&D investment',
       cov:'ok', note:'Spending, headcount and ratio can all be checked.',
       body:'R&D spending was 148 million, **11.99%** of revenue, up about 1.35 points year on year[[1]]; R&D staff numbered 412, 46.3% of headcount[[2]]. The report states all spending was **expensed**, not capitalised[[3]].',
       cites:{1:{page:45,t:'f-rd',loc:'Table 5-3',quote:'R&D spending (RMB 100m)　1.48　1.21',bbox:[64,152,531,171],score:100},
              2:{page:45,t:'f-rdp',loc:'Table 5-3',quote:'R&D headcount　412　365; ratio 46.3%',bbox:[64,171,531,190],score:100},
              3:{page:45,t:'f-rdt',loc:'page 45 note',quote:'All R&D spending was expensed',bbox:[64,240,531,280],score:100}}},
      {title:'Key risks and watch items',
       cov:'ok', note:'All four risks can be checked on page 27.',
       body:'Three quantifiable risks deserve attention: customer concentration (**41.2%** from the top five), receivables (**387 million**, 28.6% of current assets)[[1]], and compliance exposure from private deployment[[2]].\n\nTechnology iteration risk is qualitative and has no quantified financial impact.',
       cites:{1:{page:27,t:'f-r2',loc:'§3 IV (2)',quote:'the top five customers accounted for 41.2% of revenue',bbox:[64,168,531,206],score:100},
              2:{page:27,t:'f-r4',loc:'§3 IV (4)',quote:'A breach could lead to regulatory penalties and reputational damage',bbox:[64,248,531,286],score:100}}}
    ]
  }
},

/* ============================ 4. Legal document ============================ */
legal: {
  key:'legal', domain:'法律文件', domainCls:'legal', name:'Technical Services Contract (Xinglan–Huayue).docx',
  short:'Contract', kind:'DOCX', pages:9, size:'186 KB',
  parse:{elements:214, entities:12, relations:15, strategy:'clause numbering / definitions / cross-references'},
  toc:[['Payment terms',2],['Liability',4],['Warranty',4]],
  html:`
<div class="pg cover" data-p="1"><div class="stamp">CONFIDENTIAL</div>
 <div class="ct">Technical Services Contract</div><div class="ct2">No. XL-HY-2025-017</div>
 <div class="cm">Party A: Huayue Securities Co., Ltd. (sample)<br>Party B: Xinglan Technology Co., Ltd. (sample)</div></div>
<div class="plabel">Page 1</div>

<div class="pg" data-p="2"><div class="ph">XL-HY-2025-017</div>
 <h5>Clause 3　Contract price and payment</h5>
 <p class="blk" id="l-31">3.1　The total contract price is RMB 3,600,000 (three million six hundred thousand), VAT included.</p>
 <p class="blk" id="l-32">3.2　Party A pays in three instalments: (1) 30% within 10 business days of signing; (2) 60% within 10 business days after acceptance; (3) the remaining 10% after the warranty period ends with no material defect.</p>
 <p class="blk" id="l-33">3.3　Party B shall issue a VAT special invoice for the same amount before each payment.</p>
 <h5>Clause 4　Confidentiality</h5>
 <p class="blk" id="l-41">4.1　Business data, customer information and technical materials of Party A that Party B accesses in performing this contract are confidential and shall not be disclosed to third parties without written consent.</p>
 <p class="blk" id="l-42">4.2　Confidentiality survives termination of this contract for a period of three years.</p>
 <div class="pf">2</div></div>
<div class="plabel">Page 2</div><div class="gap">··· page 3 ···</div>

<div class="pg" data-p="4"><div class="ph">XL-HY-2025-017</div>
 <h5>Clause 9　Liability for breach</h5>
 <p class="blk" id="l-91">9.1　If Party B delivers late, it pays liquidated damages of 0.5‰ of the total contract price per day of delay.</p>
 <p class="blk" id="l-92">9.2　If delivery is more than 30 days late, Party A may terminate and Party B pays 20% of the total contract price and refunds all amounts received.</p>
 <h5>Clause 10　Warranty</h5>
 <p class="blk" id="l-101">10.1　The warranty period is 12 months from acceptance. Party B repairs defects free of charge during this period.</p>
 <h5>Clause 11　Dispute resolution</h5>
 <p class="blk" id="l-111">11.1　Disputes shall first be resolved through friendly negotiation; failing that, either party may sue in the competent people’s court where Party A is located.</p>
 <div class="pf">4</div></div>
<div class="plabel">Page 4</div><div class="gap">··· pages 5–9 ···</div>`,

  struct:[
    {lvl:0,name:'Preamble (number, parties)',type:'章',page:1,conf:99},
    {lvl:0,name:'Clause 3 Price and payment',type:'条款',page:2,conf:99},
    {lvl:1,name:'3.1 Total price',type:'条款',page:2,conf:99},
    {lvl:1,name:'3.2 Three instalments',type:'条款',page:2,conf:98},
    {lvl:1,name:'3.3 Invoicing',type:'条款',page:2,conf:97},
    {lvl:0,name:'Clause 4 Confidentiality',type:'条款',page:2,conf:98},
    {lvl:1,name:'4.1 Scope of confidential information',type:'条款',page:2,conf:97},
    {lvl:1,name:'4.2 Three-year survival',type:'条款',page:2,conf:96},
    {lvl:0,name:'Clause 9 Liability for breach',type:'条款',page:4,conf:99},
    {lvl:1,name:'9.1 Liquidated damages 0.5‰/day',type:'条款',page:4,conf:98},
    {lvl:1,name:'9.2 Termination and 20% penalty',type:'条款',page:4,conf:98},
    {lvl:0,name:'Clause 10 Warranty',type:'条款',page:4,conf:97},
    {lvl:1,name:'10.1 Warranty period 12 months',type:'条款',page:4,conf:97},
    {lvl:0,name:'Clause 11 Dispute resolution',type:'条款',page:4,conf:96}
  ],

  graph:{ nodes:[
    {id:'A',label:'Huayue Securities (A)',type:'主体',desc:'Buyer of the service',ext:true,occ:[{page:1,t:'l-31',quote:'Party A: Huayue Securities Co., Ltd.'}]},
    {id:'B',label:'Xinglan Tech (B)',type:'主体',desc:'Service provider',ext:true,occ:[{page:1,t:'l-31',quote:'Party B: Xinglan Technology Co., Ltd.'}]},
    {id:'C',label:'Price RMB 3.6m',type:'金额',desc:'VAT included',ext:true,occ:[{page:2,t:'l-31',quote:'The total contract price is RMB 3,600,000, VAT included'}]},
    {id:'D',label:'Three instalments',type:'义务',desc:'30% / 60% / 10%',ext:true,occ:[{page:2,t:'l-32',quote:'pays in three instalments … 30% … 60% … remaining 10%'}]},
    {id:'E',label:'Delay damages 0.5‰/day',type:'违约',desc:'Per day of delay',ext:true,occ:[{page:4,t:'l-91',quote:'liquidated damages of 0.5‰ of the total contract price per day'}]},
    {id:'F',label:'Termination + 20% penalty',type:'违约',desc:'After 30 days late',ext:true,occ:[{page:4,t:'l-92',quote:'Party A may terminate and Party B pays 20% of the total contract price'}]},
    {id:'G',label:'Warranty 12 months',type:'期限',desc:'From acceptance',ext:true,occ:[{page:4,t:'l-101',quote:'The warranty period is 12 months from acceptance'}]},
    {id:'H',label:'Confidentiality',type:'义务',desc:'Survives 3 years',ext:true,occ:[{page:2,t:'l-41',quote:'Business data, customer information and technical materials … are confidential'},{page:2,t:'l-42',quote:'survives termination of this contract for a period of three years'}]},
    {id:'I',label:'Confidentiality 3 years',type:'期限',desc:'From termination',ext:true,occ:[{page:2,t:'l-42',quote:'survives termination … for a period of three years'}]},
    {id:'J',label:'Litigation at A’s seat',type:'条款',desc:'No arbitration clause',ext:true,occ:[{page:4,t:'l-111',quote:'sue in the competent people’s court where Party A is located'}]},
    {id:'K',label:'Invoicing duty',type:'义务',desc:'Before each payment',ext:true,occ:[{page:2,t:'l-33',quote:'Party B shall issue a VAT special invoice for the same amount before each payment'}]},
    {id:'L',label:'Staff-departure gap',type:'风险',desc:'Not addressed (inferred)',inf:true,occ:[{page:2,t:'l-41',quote:'the contract does not address confidentiality after Party B’s staff leave'}]}
  ], edges:[
    {s:'A',t:'B',rel:'commissions'},{s:'A',t:'C',rel:'pays'},
    {s:'C',t:'D',rel:'in 3 parts'},{s:'B',t:'D',rel:'receives'},
    {s:'B',t:'E',rel:'bears'},{s:'B',t:'F',rel:'bears'},
    {s:'F',t:'E',rel:'escalates'},{s:'B',t:'G',rel:'warrants'},
    {s:'A',t:'H',rel:'requires'},{s:'B',t:'H',rel:'assumes'},
    {s:'H',t:'I',rel:'term'},{s:'B',t:'K',rel:'bears'},
    {s:'L',t:'H',rel:'gap'}
  ]},

  qa:[
  { id:'l1', kw:['penalty','damages','breach','late','delay'], q:'How are liquidated damages agreed?', hint:'clause lookup + computation',
    text:'The contract sets **two tiers** for late delivery:\n\n1. **0.5‰ of the total price per day**[[1]], i.e. **RMB 1,800 per day**[[c1]];\n2. if delivery is over 30 days late, Party A may terminate, and Party B pays **20%** of the total price plus a refund of amounts received[[2]], i.e. **RMB 720,000**[[c2]].\n\nThe total contract price is RMB 3.6 million[[3]].',
    cites:{1:{page:4,t:'l-91',loc:'Clause 9.1',quote:'liquidated damages of 0.5‰ of the total contract price per day',bbox:[64,118,531,150],score:100},
           2:{page:4,t:'l-92',loc:'Clause 9.2',quote:'Party A may terminate and Party B pays 20% of the total contract price',bbox:[64,152,531,206],score:100},
           3:{page:2,t:'l-31',loc:'Clause 3.1',quote:'The total contract price is RMB 3,600,000',bbox:[64,112,531,146],score:100},
           c1:{calc:'3,600,000 × 0.5‰',res:'RMB 1,800/day',from:'[1] [3]'},
           c2:{calc:'3,600,000 × 20%',res:'RMB 720,000',from:'[2] [3]'}},
    trace:[['search','bm25s + jieba','query="liquidated damages delay" → p4 (0.94)',71],
           ['read_page','PyMuPDF','page=4 → clauses 9 and 10',33],
           ['search','bm25s + jieba','query="total contract price" → p2 (0.90)',64],
           ['calculate','numexpr','3600000*0.0005 = 1800; 3600000*0.2 = 720000',2],
           ['verify','rapidfuzz','3 citations matched → 3/3',15]], secs:'1.8s'},

  { id:'l2', kw:['payment','instalment','installment','pay','warranty'], q:'How many instalments, and how much each?', hint:'clause lookup + computation',
    text:'The price is paid in **three instalments**[[1]]:\n\n1. **30%** within 10 business days of signing — RMB 1.08 million;\n2. **60%** within 10 business days after acceptance — RMB 2.16 million;\n3. the remaining **10%** after the warranty ends with no material defect — RMB 360,000[[c1]].\n\nThe warranty runs **12 months** from acceptance[[2]], and Party B invoices before each payment[[3]].',
    cites:{1:{page:2,t:'l-32',loc:'Clause 3.2',quote:'pays in three instalments … 30% … 60% … remaining 10%',bbox:[64,148,531,226],score:100},
           2:{page:4,t:'l-101',loc:'Clause 10.1',quote:'The warranty period is 12 months from acceptance',bbox:[64,236,531,268],score:100},
           3:{page:2,t:'l-33',loc:'Clause 3.3',quote:'issue a VAT special invoice for the same amount before each payment',bbox:[64,228,531,250],score:100},
           c1:{calc:'3,600,000 × 30% / 60% / 10%',res:'1.08M / 2.16M / 360K',from:'[1] [3]'}},
    trace:[['get_outline','python-docx → clause tree','hit "Clause 3 Price and payment" → page 2',12],
           ['read_page','LibreOffice → PDF → PyMuPDF','page=2 → 3 clauses',29],
           ['calculate','numexpr','3600000*[0.3,0.6,0.1]',2],
           ['verify','rapidfuzz','3 citations matched → 3/3',14]], secs:'1.6s'},

  { id:'l3', kw:['confidential','confidentiality','data','leak','privacy'], q:'How is confidentiality agreed?', hint:'clause lookup',
    text:'Confidentiality sits in **Clause 4**, with two parts:\n\n• **Scope**: business data, customer information and technical materials Party B accesses are confidential; no disclosure to third parties without written consent[[1]].\n• **Term**: it survives termination for **three years**[[2]].\n\nNote what is missing: the contract does **not** address confidentiality after Party B’s staff leave, nor any technical safeguard such as isolation in private deployment[[3]].',
    cites:{1:{page:2,t:'l-41',loc:'Clause 4.1',quote:'Business data, customer information and technical materials are confidential and shall not be disclosed',bbox:[64,258,531,300],score:100},
           2:{page:2,t:'l-42',loc:'Clause 4.2',quote:'survives termination of this contract for a period of three years',bbox:[64,302,531,326],score:100},
           3:{page:2,t:'l-41',loc:'Clause 4 (missing item)',quote:'the contract never mentions staff departure, encryption or local deployment',bbox:[64,258,531,300],score:0}},
    trace:[['get_outline','python-docx → clause tree','hit "Clause 4 Confidentiality"',11],
           ['read_page','PyMuPDF','page=2 → 4.1, 4.2',24],
           ['search','ripgrep on parsed text','"departure|encryption|local deployment" → 0 hits',37],
           ['verify','rule','first two pass; the missing item is flagged, not cited',9]], secs:'1.3s'},

  { id:'l4', kw:['dispute','court','arbitration','jurisdiction','litigation'], q:'How are disputes resolved?', hint:'clause lookup',
    text:'The contract prefers **negotiation first, litigation as fallback**: negotiation, then suit in the **competent court where Party A is located**[[1]].\n\nThere is no arbitration clause. For Party B this means any dispute would be litigated at Party A’s seat, so cross-region litigation costs should be factored in.',
    cites:{1:{page:4,t:'l-111',loc:'Clause 11.1',quote:'sue in the competent people’s court where Party A is located',bbox:[64,300,531,336],score:100}},
    trace:[['get_outline','python-docx → clause tree','hit "Clause 11 Dispute resolution" → page 4',10],
           ['search','ripgrep','"arbitration" → 0 hits',31],
           ['read_page','PyMuPDF','page=4 → 11.1',18],
           ['verify','rapidfuzz','1 citation matched → 1/1',8]], secs:'1.1s'}
  ],

  report:{
    title:'Contract review memo', tag:'Legal template',
    desc:'Structured as parties and subject — payment and liability — confidentiality and compliance — recommendations. Each finding points to a clause; matters the contract does not address are flagged as risks.',
    outline:['Parties and subject matter','Payment and liability','Confidentiality and compliance','Recommended amendments'],
    sections:[
      {title:'Parties and subject matter',
       cov:'ok', note:'Parties and price can both be checked.',
       body:'The contract is between Huayue Securities (Party A) and Xinglan Technology (Party B) for technical services, with a total price of **RMB 3.6 million** (VAT included)[[1]], paid in three instalments[[2]]. Party names and the price in figures and words are consistent.',
       cites:{1:{page:2,t:'l-31',loc:'Clause 3.1',quote:'The total contract price is RMB 3,600,000 (three million six hundred thousand)',bbox:[64,112,531,146],score:100},
              2:{page:2,t:'l-32',loc:'Clause 3.2',quote:'Party A pays in three instalments',bbox:[64,148,531,226],score:100}}},
      {title:'Payment and liability',
       cov:'part', note:'Payment and damages are clear, but the contract sets **no liability for late payment by Party A** — a one-sided structure.',
       body:'Delay damages run at **0.5‰ per day**, and beyond 30 days Party A may terminate with a **20%** penalty[[1]]. The clause binds Party B tightly while imposing nothing on Party A for late payment — a point to rebalance in negotiation.',
       cites:{1:{page:4,t:'l-91',loc:'Clause 9.1',quote:'liquidated damages of 0.5‰ of the total contract price per day',bbox:[64,118,531,150],score:100}}},
      {title:'Confidentiality and compliance',
       cov:'ok', note:'Scope and term are explicit; technical safeguards are missing and listed under recommendations.',
       body:'Confidential information covers business data, customer information and technical materials, surviving termination for **three years**[[1]]. Given that the project involves private deployment and sensitive customer data, isolation and audit requirements should be added.',
       cites:{1:{page:2,t:'l-41',loc:'Clause 4.1',quote:'Business data, customer information and technical materials … are confidential',bbox:[64,258,531,300],score:100}}},
      {title:'Recommended amendments',
       cov:'gen', note:'These recommendations are **model-written**, not contract text — legal review required.',
       body:'1. Add liability and a grace period for late payment by Party A;\n2. Extend confidentiality to Party B’s staff after departure, with a remedy;\n3. Reconsider dispute resolution — arbitration may cut cross-region litigation cost[[1]].',
       cites:{1:{page:4,t:'l-111',loc:'Clause 11.1',quote:'sue in the competent people’s court where Party A is located',bbox:[64,300,531,336],score:100}}}
    ]
  }
}

};

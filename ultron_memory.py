"""Semantic retrieval from existing local SQLite; never changes original rows."""
from __future__ import annotations
import json, logging, re, threading
from pathlib import Path
ROOT=Path(__file__).resolve().parent
MODEL=ROOT/'ultron_models'/'e5'
LOG=logging.getLogger('ultron')
_encoder=None;_lock=threading.Lock();_cache={}

def encoder():
    global _encoder
    if _encoder is None:
        from tokenizers import Tokenizer
        import onnxruntime as ort
        tok=Tokenizer.from_file(str(MODEL/'tokenizer.json'));tok.enable_truncation(max_length=128);tok.enable_padding()
        opt=ort.SessionOptions();opt.intra_op_num_threads=2;opt.inter_op_num_threads=1
        sess=ort.InferenceSession(str(MODEL/'model.onnx'),sess_options=opt,providers=['CPUExecutionProvider'])
        _encoder=(tok,sess)
    return _encoder

def vectors(texts):
    import numpy as np
    tok,sess=encoder(); e=tok.encode_batch(texts);mask=np.asarray([x.attention_mask for x in e],dtype=np.int64)
    possible={'input_ids':np.asarray([x.ids for x in e],dtype=np.int64),'attention_mask':mask,'token_type_ids':np.asarray([x.type_ids for x in e],dtype=np.int64)}
    out=sess.run(None,{x.name:possible[x.name] for x in sess.get_inputs()})[0]
    if out.ndim!=3:raise ValueError('Unexpected E5 output')
    pool=(out*mask[:,:,None]).sum(1)/np.maximum(mask.sum(1,keepdims=True),1)
    return pool/np.maximum(np.linalg.norm(pool,axis=1,keepdims=True),1e-12)

def retrieve(memory,question):
    # Only use on explicit recall queries; avoid CPU contention on every question.
    from jarvis_ai import SECRET,clean_answer
    if SECRET.search(question):return []
    with memory.connect() as con:
        rows=con.execute('SELECT id,question,answer FROM conversation ORDER BY id DESC LIMIT 40').fetchall()
    rows=[(i,q,clean_answer(a)) for i,q,a in rows if not SECRET.search(q) and not SECRET.search(a)]
    if not rows:return []
    with _lock:
        import numpy as np
        query=vectors(['query: '+question])[0]; missing=[(i,q,a) for i,q,a in rows if (i,q,a) not in _cache]
        # Avoid unbounded indexing pauses: at most 40 small passages, batches of 8.
        for j in range(0,len(missing),8):
            batch=missing[j:j+8]; vv=vectors(['passage: '+q[:220]+' '+a[:300] for _,q,a in batch])
            _cache.update(zip(batch,vv))
        for key in list(_cache):
            if key not in rows:_cache.pop(key,None)
        ranked=sorted(((float(np.dot(query,_cache[row])),row) for row in rows),key=lambda x:x[0],reverse=True)
    return [{'question':q[:180],'answer':a[:240]} for score,(_,q,a) in ranked[:3] if score>=.72]

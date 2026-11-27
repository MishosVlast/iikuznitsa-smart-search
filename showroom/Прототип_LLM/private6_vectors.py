"""Optional local encoder. Only a pinned, loopback Ollama process can receive text."""
import hashlib
import json
import sqlite3
from array import array
from contextlib import closing
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener, Request
from reply9_data import OUT as PREVIOUS

OUT=PREVIOUS.parent/"private6"
MODEL="qwen3-embedding:0.6b"
DIGEST="ac6da0dfba84a81fdbfbaf330198c33cd77c4cdfc53e8bc50eb581914a15621d"
BASE="http://127.0.0.1:11434"
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):raise ValueError("Loopback redirects are disabled")

def local_json(path,body=None):
    req=Request(BASE+path,data=json.dumps(body).encode() if body is not None else None,headers={"Content-Type":"application/json"})
    with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=40) as r:return json.load(r)

def key(s):
    return hashlib.sha256((DIGEST+"\0"+s).encode()).hexdigest()

def cached(texts,warm=False):
    """A cold offline encoder returns missing vectors to the deterministic fallback."""
    texts=list(dict.fromkeys(texts))
    if not texts:return {}
    path=OUT/"vectors.sqlite"
    if not path.exists() and not warm:return {}
    hashes={key(s):s for s in texts};vectors={}
    with closing(sqlite3.connect(path,timeout=30)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS vectors(hash TEXT PRIMARY KEY,embedding BLOB NOT NULL)")
        for h,s in hashes.items():
            row=db.execute("SELECT embedding FROM vectors WHERE hash=?",(h,)).fetchone()
            if row:vectors[s]=array("f",row[0])
    missing=[s for s in texts if s not in vectors]
    if not warm or not missing:return vectors
    models=local_json("/api/tags")["models"]
    if not any(m["name"]==MODEL and m["digest"]==DIGEST for m in models):
        raise ValueError("Pinned local encoder unavailable")
    for offset in range(0,len(missing),24):
        batch=missing[offset:offset+24]
        data=local_json("/api/embed",{"model":MODEL,"input":batch,"truncate":False,"keep_alive":"10m"})
        new={}
        for s,values in zip(batch,data["embeddings"],strict=True):
            vec=array("f",values)
            if len(vec)!=1024 or not (.99<sum(v*v for v in vec)<1.01):raise ValueError("invalid local vector")
            new[s]=vec
        with closing(sqlite3.connect(path,timeout=30)) as db,db:
            db.executemany("INSERT OR IGNORE INTO vectors VALUES(?,?)",[(key(s),v.tobytes()) for s,v in new.items()])
        vectors.update(new)
    return vectors

def cosine(a,b):
    return sum(x*y for x,y in zip(a,b))

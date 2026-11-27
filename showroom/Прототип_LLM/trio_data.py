"""Frozen shopper replies. Gold and the source offer identifiers stay local."""
import hashlib
import json
import random
from pathlib import Path
from recipient_data import OUT as PRIOR
OUT=PRIOR.parent/"trio"

def digest(data):
    return hashlib.sha256(data).hexdigest()

def put_sealed(file,rows):
    data=json.dumps(rows,ensure_ascii=False,indent=2).encode()
    if file.exists() and file.read_bytes()!=data:raise ValueError("release already exists")
    file.write_bytes(data)
    file.with_suffix(".sha256").write_text(digest(data))

def get(batch,part):
    file=OUT/f"{batch}-{part}.json"
    raw=file.read_bytes()
    if digest(raw)!=file.with_suffix(".sha256").read_text():raise ValueError("invalid release")
    return json.loads(raw)

def seal(batch):
    scenes={}
    for line in (OUT/"scenes.tsv").read_text().splitlines():
        case,scene,*ids=line.split("\t");scenes[int(case)]=(scene,ids)
    inputs=[];gold=[]
    for i,line in enumerate((OUT/f"{batch}.tsv").read_text().splitlines(),1):
        case,kind,x,gx,y,gy=line.split("\t")
        scene,skus=scenes[int(case)]
        for side,end,roles in (("a",x,gx),("b",y,gy)):
            assert len(roles)==3 and set(roles)<=set("ABC-")
            id=f"{batch}{i}{side}";who=roles[2]
            inputs.append(dict(id=id,case_id=int(case),axis="topic",reply=scene+" "+end))
            gold.append(dict(id=id,pair=id[:-1],kind=kind,requester=roles[0],payer=roles[1],learner=who,
                  sku="-" if who=="-" else skus["ABC".index(who)],gold_action="abstain" if who=="-" else "selected"))
    random.Random(8327+ord(batch)).shuffle(inputs)
    put_sealed(OUT/f"{batch}-inputs.json",inputs);put_sealed(OUT/f"{batch}-gold.json",gold)
if __name__=="__main__":
    import sys
    for b in sys.argv[1:]:seal(b)

def seal_free(batch):
    """Seal rows with individually written contexts; no template is read by the runtime."""
    inputs=[];gold=[]
    for n,line in enumerate((OUT/f"{batch}.tsv").read_text().splitlines(),1):
        case,kind,scene,x,gx,sx,y,gy,sy=line.split("\t")
        for side,ending,roles,sku in (("a",x,gx,sx),("b",y,gy,sy)):
            id=f"{batch}{n}{side}"
            inputs.append(dict(id=id,case_id=int(case),axis="topic",reply=(scene+" "+ending).strip()))
            gold.append(dict(id=id,pair=id[:-1],kind=kind,requester=roles[0],payer=roles[1],learner=roles[2],sku=sku,
                             gold_action="selected" if sku!="-" else "abstain"))
    random.Random(ord(batch)*913).shuffle(inputs)
    put_sealed(OUT/f"{batch}-inputs.json",inputs);put_sealed(OUT/f"{batch}-gold.json",gold)

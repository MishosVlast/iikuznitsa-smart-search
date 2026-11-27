"""Check excluded live catalog subjects locally; a close unrepresented family can veto a pick."""
import re
from collections import Counter
from functools import lru_cache
from private6_vectors import cached,cosine
from reply9_rules import subject_labels
from ask52_facts import read_cards

STOP_LABEL=re.compile(r"базовая версия|лицензи|цена за|поставка|стоимость|класс\w*$|сетевая версия|коробочная версия|полная версия|^тесты$|^сдо|^комплект$|^версия")
def labels(cards,groups,axis):
    out=[]
    for group in groups:
        unique={s for sku in group if sku in cards for s in subject_labels(cards[sku],axis)
                if 3<=len(s)<=145 and not STOP_LABEL.search(s)}
        out.append(sorted(unique))
    frequency=Counter(s for group in out for s in group)
    return [[s for s in group if frequency[s]<len(groups)] for group in out]

def scores(ctx,clauses):
    groups=labels(ctx.cards,ctx.groups,ctx.axis)
    positive=[c.text for c in clauses if c.role=="need"]
    if not positive:return []
    vectors=cached([*positive,*(s for group in groups for s in group)])
    return [max((cosine(vectors[t],vectors[s]) for t in positive if t in vectors for s in group if s in vectors),default=0.) for group in groups]

def conflicting(ctx,decision,clauses):
    if decision.status not in ("selected","only_evidenced") or not decision.documented:return False
    selected={s for g in decision.documented for s in g}
    sc=scores(ctx,clauses)
    inside=[v for g,v in zip(ctx.groups,sc) if selected.intersection(g)]
    outside=[v for g,v in zip(ctx.groups,sc) if not selected.intersection(g)]
    return bool(inside and outside and max(outside)>.60 and max(outside)>max(inside)+.09)

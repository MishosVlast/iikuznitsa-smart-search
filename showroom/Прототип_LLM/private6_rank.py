"""Rank public neutral descriptions on-device, with explicit out-of-menu alternatives."""
from dataclasses import dataclass
from functools import lru_cache
from private6_facets import DESCRIPTIONS
from private6_vectors import cached,cosine

@dataclass(frozen=True)
class Match:
    code:str
    score:float

@lru_cache(maxsize=1)
def sources():
    vectors=cached(DESCRIPTIONS.values())
    return {k:vectors[t] for k,t in DESCRIPTIONS.items() if t in vectors}
def neighbors(c,options):
    ref=sources();v=cached([c.text]).get(c.text)
    if not ref or v is None:return [],None
    options=set(options)
    ranked=sorted((Match(k,cosine(v,x)) for k,x in ref.items()),key=lambda m:(-m.score,m.code))
    return [m for m in ranked if m.code in options][:4],next((m for m in ranked if m.code not in options),None)
def band(score):
    if score>=.68:return "strong"
    if score>=.54:return "medium"
    return "weak"

@lru_cache(maxsize=1)
def scene_sources():
    from private6_lenses import SCENES
    v=cached(SCENES.values())
    return {k:v[t] for k,t in SCENES.items() if t in v}

def scene_guesses(clause):
    v=cached([clause.text]).get(clause.text)
    if v is None:return []
    order=sorted((Match(k,cosine(v,ref)) for k,ref in scene_sources().items()),key=lambda x:(-x.score,x.code))
    if not order:return []
    return [[m.code,band(m.score)] for m in order[:3] if m.score>=.52 and m.score>=order[0].score-.065]

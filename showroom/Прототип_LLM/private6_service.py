"""Normal entry point for the protected interpreter with a local, optional encoder."""
from contextlib import closing
from functools import lru_cache
from ask52_facts import read_cards
from private6_facets import DESCRIPTIONS
from private6_lenses import SCENES
from private6_vectors import cached
from private6_rank import sources,scene_sources
from private6_scope import analyze
from private6_shadow import labels
from private6_engine import prepare,result,local

@lru_cache(maxsize=1)
def warm_reference():
    cached([*DESCRIPTIONS.values(),*SCENES.values()],warm=True)
    sources.cache_clear()
    scene_sources.cache_clear()
    return True

def evaluate(db,groups,axis,reply,*,hybrid=True,live=False,local_encoder=True):
    encode_status="cached"
    if local_encoder and axis in ("topic","purpose","course"):
        clauses,why=analyze(reply,axis)
        if not why:
            try:
                warm_reference()
                card_words=labels(read_cards(db,groups),groups,axis)
                cached([*(s for g in card_words for s in g),*(c.text for c in clauses)],warm=True)
                encode_status="local"
            except (OSError,TimeoutError,ValueError):
                encode_status="offline_fallback"
    p=prepare(db,groups,axis,reply)
    if hybrid:
        baseline,decision,trace=result(p,live=live)
    else:
        baseline=decision=local(p);trace={}
    return p,baseline,decision,trace,encode_status

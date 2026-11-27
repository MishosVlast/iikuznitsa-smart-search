"""Apply conditions to an explicitly requested SKU without substituting its siblings."""
import re
from decimal import Decimal
from dataclasses import replace

ADDON_WORD=re.compile(r"anydesk|any|desk|solo|standard|advanced|ultimate|для|к|в|у|нас|на|тариф\w*|нуж\w*|хоч\w*|хот\w*|требу\w*|еще|одн\w*|одновременн\w*|добав\w*|дополнительн\w*|сеанс\w*|сесси\w*|подключени\w*|расширени\w*|эт\w*|оплачен\w*|уже|действующ\w*")

def qualified_sku(db,query,raw):
    from night_policy import (LIMIT,POST_LIMIT,UNCONFIRMED_RIGHT,analyze,baseline_search,matches,
                              norm,price_limit,product_rows,result,verified)
    from night_addons import fetch
    from search_b import EXPLICIT_ID
    if raw['interpretation']['mode']!='exact_id':return None
    markers=list(EXPLICIT_ID.finditer(query))
    if len(markers)!=1 or not (sku:=raw['interpretation'].get('offer_id')):return None
    mark=markers[0]
    typed=next(v for v in mark.groups() if v is not None)
    if not typed.isdecimal() or typed!=sku:return None
    if mark.group(0).startswith(('#','№')) and query[:mark.start()].strip():return None
    rest=norm((query[:mark.start()]+' '+query[mark.end():]).strip()).strip(' .,;:!?')
    if not rest:return None
    reading=analyze(rest)
    spans=list(LIMIT.finditer(rest)) or list(POST_LIMIT.finditer(rest))
    limits=[]
    for i,span in enumerate(spans):
        a=spans[i-1].end() if i else 0
        b=spans[i+1].start() if i+1<len(spans) else len(rest)
        if limit:=price_limit(rest[a:b]):limits.append(limit)
    ceilings=[(op,amount) for op,amount in limits if op in ('le','lt')]
    if limits:reading.attrs['price_limit']=min(ceilings,key=lambda x:Decimal(x[1])) if ceilings else limits[0]
    card=fetch(db,sku)
    nothing=dict(result('empty',reading),requested_sku=sku)
    if not card or matches(UNCONFIRMED_RIGHT,rest):return nothing

    remainder=LIMIT.sub(' ',rest)
    remainder=POST_LIMIT.sub(' ',remainder)
    remainder=re.sub(r'\bне (?:показыва\w*|предлага\w*)\b',' ',remainder)
    remainder=remainder.strip(' .,;:!?')
    # Keep all non-price conditions. The base search must confirm the requested
    # card with those words, or a dedicated catalogue check must establish them.
    if remainder:
        strict=baseline_search(db,'SKU '+sku+' '+remainder) if limits else raw
        confirmed=any(c['id']==sku for c in strict['results'])
        if reading.family=='I05' and reading.role=='addon' and all(ADDON_WORD.fullmatch(w) for w in re.findall(r'\w+',remainder)):
            if reading.ask or not reading.variant:
                question=result('ask',reading,axis='variant')
                question['question']='К какому действующему тарифу AnyDesk нужно подключить расширение?'
                return question
            full=next((c for c in product_rows(db,'I05') if c['id']==sku),None)
            conditions=replace(reading,attrs={k:v for k,v in reading.attrs.items() if k!='price_limit'})
            confirmed=full is not None and verified(full,conditions,'addon')
        if not confirmed:return nothing
    price=Decimal(str(card['price']))
    unmet=[]
    for op,amount in limits:
        bound=Decimal(amount)
        if not {'le':price<=bound,'lt':price<bound,'ge':price>=bound,'gt':price>bound}[op]:
            unmet.append(op)
    if unmet:
        if set(unmet)<={'le','lt'}:
            bound=min(Decimal(amount) for _,amount in ceilings)
            if bound<price<=bound*Decimal('1.10'):nothing['budget_alternative']=card
        return nothing
    return result('pick',reading,[card])

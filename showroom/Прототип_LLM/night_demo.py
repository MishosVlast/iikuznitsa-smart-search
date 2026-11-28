"""A local catalogue consultation with sealed DeepSeek replays and buyer clarification."""
import argparse
from contextlib import closing
from decimal import Decimal
from functools import lru_cache
import html
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
from urllib.parse import parse_qs,urlencode,urlsplit

from product_labels import apply_catalog_labels, separate_offer
from night_inventory import OUT,open_catalog,target_specs
from night_policy import IF_ADDON,STATION_EVIDENCE,analyze,comparison,evaluate,norm,plain_family_query,segments
from night_addons import fetch, selection
from night_ten_fixtures import read
from night_ten_live import packet as old_packet
from night_ten_live_v2 import packet as new_packet
from search_c import product_query
from web_c import extra_content

E=html.escape
CSS="""
:root{color-scheme:light;--text:#14212c;--muted:#415667;--border:#d9e3ea;--accent:#075b77;background:#f2f7fa;color:var(--text);font:16px/1.53 system-ui,sans-serif}
body{max-width:1070px;margin:auto;padding:28px 16px 52px}header{margin-bottom:20px}h1{font-size:clamp(1.75rem,4vw,2.5rem);line-height:1.15;margin:0 0 8px}h2{font-size:1.35rem}
a{color:var(--accent);text-underline-offset:3px}nav,section,form.search{border:1px solid var(--border);border-radius:11px;background:white;padding:16px;margin-block:14px}
nav a{display:inline-block;margin:2px 14px 2px 0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}
article{border:1px solid var(--border);border-radius:10px;padding:13px;background:#fbfdff}article h3{margin:0;font-size:1rem}
label{display:block;font-weight:650}textarea,input{box-sizing:border-box;width:100%;margin:7px 0 12px;border:1px solid #8eabbc;border-radius:6px;padding:8px;font:inherit;color:var(--text)}
button{border:0;border-radius:6px;background:var(--accent);color:white;padding:7px 12px;font:inherit;font-weight:650;cursor:pointer}
.inline{display:inline}.small{color:var(--muted);font-size:.92em}details{margin-top:14px}summary{cursor:pointer;color:var(--accent)}
ul{padding-left:20px}blockquote{margin:13px 0 0;padding-left:13px;border-left:3px solid #aac2d0}
@media (max-width:560px){body{padding:18px 10px 32px}.grid{grid-template-columns:1fr}}
"""
ROLE={"new":"Новая лицензия","renew":"Продление","support":"Техническая поддержка","renew_support":"Продление сопровождения",
      "upgrade":"Обновление","cross":"Переход с другого решения","media":"Дистрибутив","addon":"Расширение",
      "subscription":"Подписка","base":"Самостоятельная поставка","unclear":"Нужно уточнить"}
REASON={"new":"В запросе указана покупка самой лицензии. Ниже позиции этого типа поставки.",
        "renew":"Для сохранения действующих прав нужны позиции с типом «Продление».",
        "support":"Сопровождение выбирается среди сертификатов технической поддержки.",
        "renew_support":"В позиции должны быть указаны продление и техническая поддержка.",
        "upgrade":"Подходят позиции для обновления указанного продукта.",
        "cross":"Каталог выделяет переход с другого продукта в отдельный тип поставки.",
        "media":"Подходят позиции, обозначенные в каталоге как установочный дистрибутив.",
        "addon":"Подбор дополнения учитывает указанный тариф и тип расширения.",
        "subscription":"Подбор подписки учитывает указанные срок и число пользователей."}
DETAIL={"535950":"Месячная ставка при покупке тарифа на год.","541589":"В карточке указан срок лицензии один год.",
        "541591":"В карточке указан срок лицензии один год."}
STAGE_OUT=OUT.parent/"stage"
TITLES={"old":"Прежний формат DeepSeek","new":"Новый формат DeepSeek",
        "rules":"Правила","local":"Локальная проверка"}

@lru_cache(maxsize=1)
def saved_models():
    current={}
    for batch in "DBCE":
        path=OUT/f"{batch}-model-first.json"
        if path.exists():
            current.update({r["sha"]:r["model"] for r in read(batch,"model-first")})
    release=OUT.parents[1]/"пять-этапов"/"model.json"
    if release.is_file():
        for row in json.loads(release.read_text()):
            if row.get("origin")=="api" and row.get("model"):
                _,sha,_=new_packet(row["q"])
                current[sha]=row["model"]
    return current

def model_for(query):
    if not analyze(query).family:return None
    for get in (new_packet,old_packet):
        try:_,sha,_=get(query)
        except ValueError:continue
        model=saved_models().get(sha)
        if model:return model
    return None

def link(path,**values):
    return E(path+"?"+urlencode(values))

def money(amount):
    text=str(amount).replace(".",",")
    integer,sep,fraction=text.partition(",")
    integer=f"{int(integer):,}".replace(","," ")
    return integer+(sep+fraction if fraction and int(fraction) else "")+" ₽"

def option_card(db,c,query,reply,allow_select,chosen,*,navigate=None):
    full=fetch(db,c["id"])
    if not full:return ""
    label=c.get("role") or ", ".join(sorted({v for k,v in full["params"] if k=="Тип лицензии"}))
    if "anydesk" in norm(c["name"]) and IF_ADDON.search(norm(c["name"])):label="Расширение тарифа"
    details=DETAIL.get(c["id"],"")
    if c["id"] in STATION_EVIDENCE:details="Поставка для одного рабочего места."
    note=f'<p class="small">{E(details)}</p>' if details else ""
    role=f'<p class="small">{E(label)}</p>' if label else ""
    select=(f'<p><a href="{link("/",q=query,reply=reply or "",sku=c["id"])}">Показать дополнения</a></p>'
            if allow_select and c["id"]!=chosen else "")
    if select and navigate:
        select = navigate("Подобрать дополнения", q=query, sku=c["id"])
    return f'''<article data-sku="{c["id"]}"><h3>{E(c["name"])}</h3>{role}{note}
<p>{money(full["price"])} · SKU {c["id"]}</p><a href="{E(full["url"])}">Карточка Softline</a>{select}</article>'''

def advisor_addons(db, result, parent_id, heading):
    def price(card):
        offer = fetch(db, card["id"])
        return f'{money(offer["price"])} · SKU {card["id"]}' if offer else ""

    apply_catalog_labels(db, result)
    return extra_content(result, parent_id, addon_route="/assist", return_route="/assist?result=",
                         addon_heading=heading, addon_price=price)

def search_form(query):
    return f'''<form class="search" method="get" action="/"><label for="q">Что нужно подобрать?</label>
<textarea name="q" id="q" maxlength="1000" required placeholder="Например, продлеваем Kaspersky Small Office Security на 5 ПК">{E(query)}</textarea>
<button>Подобрать</button></form>'''

def describe(answer):
    if answer["items"]:
        return "SKU " + ", ".join(answer["items"])
    return answer["question"] or "Подходящее предложение не подтверждено."

INK_BUTTONS = {
    "черный": ("Чёрные", "Теперь нужны чёрные чернила."),
    "голубой": ("Голубые", "Теперь нужны голубые чернила."),
    "пурпурный": ("Пурпурные", "Теперь нужны пурпурные чернила."),
    "желтый": ("Жёлтые", "Теперь нужны жёлтые чернила."),
}


def customer(db,params,*,embedded=False,provider=None,trace=None,save_selection=None,save_dialog=None,target_for=None):
    q=params.get("q","")
    turns = params.get("turns", [params[k] for k in ("first", "second", "reply") if params.get(k)])
    cursor = params.get("dialog")

    def dialog_fields():
        nonlocal cursor
        if save_dialog and not cursor:
            cursor = save_dialog(q, turns)
        if cursor:
            return {"dialog": cursor}
        fields = {"q": q}
        fields.update(zip(("first", "second"), turns))
        return fields
    reply=". ".join(turns) or None
    if len(turns)>1:
        from fragment_search import candidates
        from shop_search import index
        if candidates(index(db),q):reply=" :: ".join(turns)
    sku=params.get("sku") or None
    def navigate(label, **fields):
        if not embedded:
            return f'<a href="{link("/", **fields)}">{E(label)}</a>'
        if "sku" in fields and (turns or cursor):
            fields = {"sku": fields["sku"], **dialog_fields()}
            if not cursor and turns:
                fields["reply"] = turns[-1]
                fields.update(zip(("first", "second"), turns[:-1]))
        inputs="".join(f'<input type="hidden" name="{key}" value="{E(value)}">' for key,value in fields.items())
        return f'<form class="consult-choice" action="/assist" method="post">{inputs}<button>{E(label)}</button></form>'

    def offer(card, selectable=False):
        return option_card(db,card,q,reply,selectable,sku,navigate=navigate if embedded else None)

    form="" if embedded else search_form(q)
    shortcuts="" if embedded else "<nav>"+"".join(f'<a href="{link("/",q=row["query"])}">{E(row["query"])}</a>' for row in target_specs())+"</nav>"
    if not q:return form+shortcuts
    requested = product_query(q)
    refined = product_query(reply) if reply else None
    if not analyze(requested).family:
        from night_policy import recovered_family_query
        corrected = recovered_family_query(requested)
        if corrected:
            form += f"<p>Исправлена раскладка: {E(corrected)}</p>"
    model=model_for(requested) if not refined else None
    replies = tuple(product_query(turn) for turn in turns)
    sides=evaluate(db,requested,reply=refined or None,replies=replies,model=model)
    model_origin="saved" if model else "local"
    if (provider and not sku and not model and not reply and sides["rules"]["action"]=="ask"
            and sides["local"]["action"] in {"pick","empty"} and analyze(requested).family):
        model,model_origin=provider(requested)
        if model:
            sides=evaluate(db,requested,model=model)
    # Apply DeepSeek only when its proof passes the local check and it resolves
    # the uncertainty left by the simpler rules. The same catalogue filters apply.
    need_model=sides["trace"].get("need_model")
    accepted_model=need_model or (sides["trace"].get("model_used") and sides["rules"]["action"]=="ask")
    answer=sides["hybrid"] if accepted_model else sides["local"]
    proof_flag=' data-model-confirmed="true"' if accepted_model else ""
    summary=""
    if answer.get("spelling_prompt") and not answer["items"]:
        summary=f'<section><h2>Уточните название товара</h2><p>{E(answer["spelling_prompt"])}</p></section>'
    elif answer.get("candidate_queries") and not answer["items"]:
        summary=""  # The labelled alternatives below are the next customer action.
    elif answer["action"]=="ask":
        summary=f'<section{proof_flag}><h2>{E(answer["question"] or "Какой вариант вам нужен?")}</h2>'
        contrasted=comparison(db,answer["attributes"].get("comparison",()))
        if contrasted:
            facts=""
            if {k for k,_ in contrasted}=={"I02","I10"}:
                facts="<p>Office 2024 оформляется бессрочно на один ПК. Microsoft 365 Family действует год и рассчитан на шесть пользователей.</p>"
            summary+=facts+"<div class=\"grid\">"+"".join(offer(card) for _,card in contrasted)+"</div>"
        if not save_dialog and len(turns) >= 3:
            summary += "<p>Продолжить подбор можно новым запросом. Укажите в нём действующие условия.</p>"
        summary+="</section>"
    elif answer["action"]=="empty":
        attrs=answer["attributes"]
        details=("В карточках указаны цены выгрузки. Сумма годового платежа в них не подтверждена." if attrs.get("unconfirmed_total") else
                 "В снимке каталога есть позиции для продления MaxPatrol EPP. Доступную первоначальную лицензию подтвердить не удалось."
                 if answer["family"]=="I09" and answer["role"]=="new" else
                 "В проверенном снимке каталога не нашлось позиции, которая одновременно удовлетворяет указанным условиям.")
        if answer.get("requested_sku"):
            details=f'По артикулу {answer["requested_sku"]} не удалось подтвердить все указанные условия.'
        if answer.get("purchase_cancelled"):
            summary='<section data-decision="empty"><h2>Подбор остановлен</h2><p>Вы отменили покупку.</p></section>'
        else:
            summary=f'<section data-decision="empty"{proof_flag}><h2>Подходящее предложение не подтверждено</h2><p>{E(answer.get("empty_reason") or details)}</p></section>'
        if card := answer.get("budget_alternative"):
            ceiling = Decimal(attrs["price_limit"][1])
            delta = Decimal(str(card["price"])) - ceiling
            summary += (f'<section data-alternative="budget"><h2>Вариант на {money(delta)} дороже</h2>'
                        + offer(card) + '</section>')
    else:
        items = list(answer["cards"])
        family_query = plain_family_query(q) if not reply else None
        if (family_query or norm(q).strip()) in ("anydesk","any desk") and not reply and len(items)==3:
            addon = fetch(db,"404144")
            if addon and "custom namespace" in norm(addon["name"]) and "standard" in norm(addon["name"]):
                items.append(addon)
        separate_id, heading = separate_offer(items)
        secondary = [card for card in items if card["id"] == separate_id]
        items = [card for card in items if card["id"] != separate_id]
        if secondary:
            answer = dict(answer, items=[card["id"] for card in items + secondary])
        note=f'<p class="small">Доступных позиций по условиям — {len(items)}.</p>' if len(items)<4 else ""
        cards="".join(offer(k, True) for k in items)
        reason=REASON.get(answer["role"]) if sides["trace"].get("roles") or reply else None
        rationale=f"<p>{E(reason)}</p>" if reason else ""
        heading_text = "Подходящие предложения"
        if "tariff_comparison" in answer:
            cheaper, difference = answer["tariff_comparison"]
            heading_text = "Сравнение тарифов AnyDesk"
            rationale = (f"<p>За год AnyDesk {E(cheaper)} дешевле на {money(difference)}.</p>"
                         if cheaper else "<p>Годовая цена обоих тарифов одинакова. Разница — 0 ₽.</p>")
            note = ""
        summary=f'<section data-decision="pick"{proof_flag}><h2>{heading_text}</h2>{rationale}{note}<div class="grid">{cards}</div></section>'
        if target_for and (target := target_for(db, items + secondary)):
            url, label = target
            summary += f'<a class="target-link" href="{E(url)}">{E(label)} ↗</a>'
        if save_dialog and (colors := answer.get("ink_colors")):
            controls = []
            for color, (label, change) in INK_BUTTONS.items():
                if color not in colors:
                    continue
                controls.append(navigate(label, **dialog_fields(), reply=change))
            printer = E(answer["ink_printer"])
            proof = answer.get("ink_source")
            source = f'<p><a href="{E(proof)}">Спецификация производителя</a></p>' if proof else ""
            summary += (f'<section class="ink-colors"><h2>Другие цвета для {printer}</h2>'
                        + "".join(controls) + source + "</section>")
        if secondary:
            summary += (f'<section data-secondary-offer="{separate_id}"><h2>{E(heading)}</h2>'
                        + offer(secondary[0], True) + '</section>')
        if (family_query or q) in {row["query"] for row in target_specs()} and not reply and not sku and items and len(answer["items"])<4:
            extra = selection(db, q, answer, items[0]["id"])
            if extra:
                summary += advisor_addons(db, extra, "", f'В дополнение к {items[0]["name"]}')
        if sku and sku in answer["items"]:
            query = q + (" " + reply if reply else "")
            chosen = selection(db, query, answer, sku)
            heading = f"Дополнения для SKU {sku}"
            if chosen and chosen.get("recommendation", {}).get("status") in {"options", "shown"}:
                parent_id = save_selection(query, chosen) if save_selection else ""
                summary += advisor_addons(db, chosen, parent_id, heading)
            else:
                summary += (f'<section><h2>{heading}</h2>'
                            '<p>К выбранной поставке пока нет проверенных дополнений по указанным условиям.</p></section>')
    can_reply = bool(save_dialog) or (len(turns) < 3 and not sku)
    can_revise = answer.get("needs_dialogue") or (save_dialog and (answer["family"] or cursor))
    if can_reply and not answer.get("purchase_cancelled") and (answer["action"] == "ask" or can_revise):
        hidden = "".join(f'<input type="hidden" name="{key}" value="{E(value)}">'
                         for key,value in dialog_fields().items())
        method, action = ("post", "/assist") if embedded else ("get", "/")
        label, button = ("Ваш ответ", "Уточнить") if answer["action"] == "ask" else ("Изменить условия", "Обновить подбор")
        summary += f'''<form class="consult-reply" method="{method}" action="{action}">{hidden}
<label for="reply">{label}</label><input id="reply" name="reply" maxlength="400" required><button>{button}</button></form>'''
    if answer.get("capability_note"):
        source = E(answer["capability_source"])
        summary = f'<p>{E(answer["capability_note"])} <a href="{source}">Описание и условия</a></p>' + summary
    if answer.get("spelling_prompt") and answer["items"]:
        summary=f'<p>{E(answer["spelling_prompt"])}</p>'+summary
    if answer.get("discovery") and answer["items"]:
        summary="<p>Для описанной задачи в проверенном каталоге подходит "+E(answer["discovery"])+".</p>"+summary
    if options:=answer.get("candidate_queries"):
        labels=answer.get("candidate_labels",{})
        title=answer["question"] if labels else "Какое написание вы имели в виду?"
        links=[navigate(labels.get(option,option),q=option) for option in options]
        summary+=f"<section><h2>{E(title)}</h2>"+" · ".join(links[:4])
        if len(links)>4:summary+="<details><summary>Остальные поставки</summary>"+" · ".join(links[4:])+"</details>"
        summary+="</section>"
    if embedded:
        mode = ("Использован сохранённый ответ DeepSeek, проверенный по каталогу."
                if accepted_model else "Использован локальный подбор по каталогу.")
        if accepted_model and not need_model and model_origin=="live":
            mode="Использован ответ DeepSeek на этот запрос, проверенный по каталогу."
        elif model_origin in {"timeout","busy","error","invalid","budget","size"}:
            mode="Подбор продолжен локально по условиям запроса."
        elif model_origin=="live" and not accepted_model:
            mode="После проверки ответа DeepSeek использован локальный подбор."
        if trace is not None:
            origin = "local"
            if accepted_model:
                origin = "live" if not need_model and model_origin == "live" else "saved"
            elif model_origin not in {"local", "saved"}:
                origin = "fallback"
            trace.update(source=origin, provider_status=model_origin,
                         action=answer["action"], items=answer["items"], selected=sku)
        return form+summary+f'<p class="consult-mode">{mode}</p>'
    model_title=f'Распознал вид поставки «{E(ROLE[model["role"]])}».' if model else "В этом подборе использован локальный поиск."
    if need_model:model_title="По описанию задачи определил тему уточнения."
    summary+=f'<details><summary>Сравнение поиска, правил и DeepSeek</summary><p>Базовый поиск · {E(describe(sides["prior"]))}</p>'
    summary+=f'<p>Правила · {E(describe(sides["rules"]))}</p><p>DeepSeek · {model_title} {E(describe(sides["hybrid"]))}</p>'
    if accepted_model and model and not need_model:
        parts=segments(q)
        quotes=" · ".join(parts[i] for i in model["proof"])
        summary+=f'<blockquote>{E(quotes)}</blockquote>'
    summary+="</details>"
    return form+summary+shortcuts

def stage(db,params):
    batch=params.get("batch","A")
    if batch not in ("A","retest"):raise ValueError("batch")
    raw=json.loads((STAGE_OUT/f"{batch}-results.json").read_bytes())
    seeds={d["id"]:d["text"] for d in json.loads((STAGE_OUT/f"{batch}-inputs.json").read_bytes())}
    key=params.get("id","A07a" if batch=="A" else "N03a")
    row=next(x for x in raw if x["id"]==key)
    linkset=" ".join(f'<a href="{link("/stage",batch=batch,id=x)}">{x}</a>' for x in sorted(seeds))
    lanes=[]
    for arm in ("old","new","rules","local"):
        d=row["answers"][arm]
        speaker=(row["raw"].get(arm) or {}).get("learner")
        text="Модель предложила слушателя." if speaker and speaker!="?" else "Слушатель требует подтверждения." if speaker=="?" else ""
        cards="".join(option_card(db,fetch(db,sku),"",None,False,None) for sku in d["items"])
        status="Подтверждён курс." if d["items"] else "Уточнить, кого зачислили."
        lanes.append(f'<section><h2>{TITLES[arm]}</h2><p>{text}</p><p>{status}</p>{cards}</section>')
    return f'''<nav><a href="{link("/stage",batch="A",id="A07a")}">Новые пары</a>
<a href="{link("/stage",batch="retest",id="N03a")}">Три прежние ошибки</a></nav><nav>{linkset}</nav>
<blockquote>{E(seeds[key])}</blockquote><div class="grid">{"".join(lanes)}</div>'''

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path=urlsplit(self.path)
        if path.path not in ("/","/stage"):self.send_error(404);return
        try:
            values=parse_qs(path.query,max_num_fields=8,keep_blank_values=True)
            params={k:vs[0] for k,vs in values.items()}
            if set(params)-{"q","reply","first","second","sku","batch","id"}:raise ValueError("parameter")
            if len(params.get("q",""))>1000 or any(len(params.get(k,""))>400 for k in ("first","second","reply")):raise ValueError("length")
            with closing(open_catalog()) as db:
                content=customer(db,params) if path.path=="/" else stage(db,params)
            output=f'''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Консультант по каталогу Softline</title><style>{CSS}</style><header><h1>Консультант по каталогу Softline</h1>
<a href="/">Десять целей Softline</a> · <a href="/stage">Заявка и зачисление</a>
<p class="small">Снимок каталога от 25 ноября 2026 года. Цены показаны по карточкам этой выгрузки.</p></header>{content}</html>'''.encode()
        except (ValueError,KeyError,StopIteration,FileNotFoundError):
            self.send_error(400);return
        self.send_response(200)
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(output)))
        self.end_headers();self.wfile.write(output)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--port",default=8790,type=int)
    args=p.parse_args()
    ThreadingHTTPServer(("127.0.0.1",args.port),Handler).serve_forever()

"""Local Softline-style storefront, using the existing C search and journal."""
from contextlib import closing
from html import escape
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from product_labels import product_label, separate_offer
from search_b import FULL_WORD, SUPPORT_WORD, normalize
from web_b import MAX_QUERY, format_result, main
from search_c import recommendation
from web_c import extra_content, CHandler, CHOICES_SCHEMA, SELECTION_SCHEMA, UPGRADE_SCHEMA

STYLE = Path(__file__).with_suffix(".css").read_text(encoding="utf-8")
EXAMPLE = "Astra Linux 1.8 для рабочей станции"


def hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{escape(value, quote=True)}">'


def render_card(card, facts, select):
    title = escape(product_label(card))
    url = escape(card["url"], quote=True)
    vendor = escape(card.get("vendor") or "")
    description = escape(" · ".join(dict.fromkeys(facts)))
    return (f'<li class="offer"><div class="offer-body"><small>{vendor}</small>'
            f'<h3><a href="{url}">{title}</a></h3><p>{description}</p>'
            f'<span class="sku">SKU {escape(card["id"])}</span></div><div class="actions">'
            f'<a class="shop" href="{url}">Открыть в магазине ↗</a>{select}</div></li>')


def storefront_page(query="", result=None, message="", extra="", parent_id="", advisor=False):
    start = result is None
    query_field = (f'<form id="catalog-search" class="search" action="/search" method="post">{hidden("request_id", uuid4().hex)}'
                   f'<input aria-label="Поиск по каталогу" id="query" type="search" name="query" required '
                   f'maxlength="{MAX_QUERY}" value="{escape(query)}" placeholder="Продукт, производитель или артикул (SKU)">'
                   '<button aria-label="Найти"><span class="lens" aria-hidden="true"></span></button></form>')
    notice = f'<p role="alert">{escape(message)}</p>' if message else ""
    consult_action = ('<button class="consult-entry" form="catalog-search" formaction="/assist" formnovalidate>'
                      'Подобрать с помощником →</button>' if advisor else "")
    if start:
        content = (f'<div class="intro"><h1>Поиск по каталогу</h1>{query_field}'
                   f'<form class="example" method="post" action="/search">{hidden("request_id",uuid4().hex)}'
                   f'<span>Например</span><button name="query" value="{EXAMPLE}">{EXAMPLE}</button></form>'
                   f'{consult_action}</div>')
    else:
        question = result.get("clarification")
        assistant = ""
        if question:
            free = ""
            if question.get("kind") != "upgrade":
                free = (f'<form class="reply" method="post" action="/clarify">{hidden("parent_id",parent_id)}'
                        f'{hidden("token",question["token"])}<label>Свой ответ '
                        '<input name="reply" required maxlength="120" placeholder="Например, нужна техподдержка"></label>'
                        '<button>Применить</button></form>')
            assistant = f'<aside class="assistant"><small>Помощник по подбору</small>{extra}{free}</aside>'
            extra = ""
        elif result["interpretation"]["mode"] != "exact_id":
            extra = ""
        secondary_id, _ = separate_offer(result["results"])
        count = len(result["results"]) - int(secondary_id is not None)
        target_link = ""
        if result.get("catalog_target"):
            url, label = result["catalog_target"]
            target_link = f'<a class="target-link" href="{escape(url)}">{escape(label)} ↗</a>'
        title = f'По запросу «{escape(query)}» найдено' if len(query)<=72 else 'Результаты поиска'
        content = (f'<h1>{title}</h1><div class="tab">Товары <b>{count}</b></div>'
                   f'{consult_action}{assistant}{format_result(result, parent_id, render_card, target_link)}{extra}{result.get("addon_preview", "")}')
    header_search = "" if start else query_field
    return storefront_shell(content, header_search, notice)


def storefront_shell(content, header_search="", notice=""):
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Softline · Умный поиск</title>
<style>{STYLE}</style></head><body><header><div class="wrap bar"><a class="brand" href="/">Softline</a>
<span class="demo">Демонстрация умного поиска</span>{header_search}</div></header>
<main class="wrap"><p class="snapshot">Конкурсный прототип. Вводите только товарные запросы.</p>{notice}{content}</main></body></html>""".encode()


class StorefrontHandler(CHandler):
    render_page = staticmethod(storefront_page)

    def send_page(self, status, **values):
        cards = (values.get("result") or {}).get("results", [])
        if cards:
            ids = [card["id"] for card in cards]
            placeholders = ",".join("?" for _ in ids)
            with closing(sqlite3.connect(self.server.catalog_uri, uri=True)) as db:
                result = values["result"]
                if (len(cards) < 4 and result["interpretation"]["mode"] != "exact_id"
                        and not result.get("clarification") and not result.get("offer_question")):
                    preview = recommendation(db, {"results": [cards[0]]}, values.get("query", ""))
                    if preview.get("status") in {"options", "shown"}:
                        result["addon_preview"] = extra_content({"results": [cards[0]], "recommendation": preview}, "")
                vendors = dict(db.execute(f"SELECT id, vendor FROM offers WHERE id IN ({placeholders})", ids))
            for card in cards:
                card["vendor"] = vendors.get(card["id"])
        super().send_page(status, **values)

    def read_form(self):
        form = super().read_form()
        if self.path != "/clarify" or not form or set(form) != {"reply", "parent_id", "token"}:
            return form
        replies = form.pop("reply")
        # Only map an unambiguous affirmative role. Other wording goes back to the question.
        reply = normalize(replies[0]) if len(replies) == 1 else ""
        form["choice"] = ["unknown"]
        for key, phrase in (("support", SUPPORT_WORD), ("full", FULL_WORD)):
            if re.fullmatch(rf"(?:(?:мне |нам )?(?:нуж(?:на|ны|ен|но)|требуется|хочу) )?(?:{phrase})", reply):
                form["choice"] = [key]
                break
        return form


if __name__ == "__main__":
    main(StorefrontHandler, (CHOICES_SCHEMA, SELECTION_SCHEMA, UPGRADE_SCHEMA), __doc__)

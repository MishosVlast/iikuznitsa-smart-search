"""Serve the local Search B form and its final SQLite search journal."""

import argparse
import upgrade_search
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from product_labels import product_label, separate_offer
from search_b import search


MAX_QUERY = 240
REQUEST_ID = re.compile(r"[0-9a-f]{32}")
SCHEMA = """
CREATE TABLE IF NOT EXISTS search_events (
    request_id TEXT PRIMARY KEY,
    created_at_utc TEXT NOT NULL,
    query TEXT NOT NULL,
    interpretation_json TEXT NOT NULL,
    shown_ids_json TEXT NOT NULL,
    outcome TEXT NOT NULL,
    result_json TEXT NOT NULL
)
"""
STATUS = {
    "ok": "Подходящие предложения",
    "partial": "Найдено меньше четырёх подходящих предложений",
    "unconfirmed": "Каталог не подтвердил все обязательные условия",
    "no_matches": "Подходящих предложений не найдено",
}


def format_result(result, parent_id="", render_card=None, target_link=""):
    intent = result["interpretation"]
    target = intent["target"] or "Поиск по названию"
    conditions = [intent["role"], *intent["purpose"], *intent["versions"], *intent["terms"]]
    conditions.extend(f"Редакция {edition}" for edition in intent.get("requested_editions", ()))
    if intent.get("license_model"):
        conditions.append(upgrade_search.LICENSE_MODELS[intent["license_model"]])
    if intent.get("seats"):
        conditions.append(f'Пользователей: {intent["seats"]}')
    if intent.get("excluded"):
        conditions.append(f'Без {intent["excluded"]}')
    if intent.get("bundled_support"):
        conditions.append("Техподдержка входит в лицензию")
    if intent.get("duration_months") is not None:
        duration = {"license": "Срок лицензии", "support": "Срок поддержки"}.get(
            intent.get("duration_field"), "Срок",
        )
        conditions.append(f'{duration} {intent["duration_months"]} мес.')
    if intent.get("quantity"):
        number, unit = intent["quantity"]
        conditions.append(f'{number} · {unit}')
    if intent["offer_id"]:
        conditions.insert(0, f'SKU {intent["offer_id"]}')

    notes = []
    if result.get("choose_offer"):
        notes.append("Под запрос подходят несколько предложений. Проверьте редакцию и условия поставки.")
    if result.get("transliterated_query"):
        notes.append(f'Распознано название: {result["transliterated_query"]}.')
    if result.get("spelling_query"):
        notes.append(f'Исправлено написание: {result["spelling_query"]}.')
    if result.get("layout_query"):
        notes.append(f'Поиск в другой раскладке: {result["layout_query"]}.')
    if intent["mode"] == "lexical":
        notes.append("Лексический поиск по названиям.")
    if result["status"] == "partial":
        notes.append(f'На этом пути подтверждено предложений: {result["candidate_count"]}.')
    if "несколько ролей" in intent["unsupported"]:
        notes.append("В запросе указаны и полная версия, и техподдержка. Укажите, какое предложение нужно найти.")
    elif intent["unsupported"]:
        notes.append("Для указанного условия требуется отдельное подтверждение.")
    if intent["offer_id"] and result["status"] == "no_matches":
        notes.append("В этом срезе нет указанного SKU.")

    def select_offer(sku):
        if "recommendation" not in result or not parent_id:
            return ""
        return (
            '<form action="/select-offer" method="post">'
            f'<input type="hidden" name="parent_id" value="{escape(parent_id, quote=True)}">'
            f'<input type="hidden" name="sku" value="{escape(sku, quote=True)}">'
            '<button>Выбрать товар</button></form>'
        )

    separate_id, section_title = separate_offer(result["results"])
    cards = []
    secondary = []
    for card in result["results"]:
        group = secondary if card["id"] == separate_id else cards
        facts = [*card["purpose"], *card["edition"]]
        if card["role"] or not card.get("hardware"):
            facts.insert(0, card["role"] or "Тип лицензии не указан")
        facts.extend(card["architecture"] + card["support_level"] + card["support_term"])
        if card.get("license_package"):
            facts.append(card["license_package"])
        name = escape(product_label(card))
        url = escape(card["url"], quote=True)
        select = select_offer(card["id"]) if intent["mode"] != "exact_id" else ""
        fact_line = f'<p>{escape(" · ".join(facts))}</p>' if facts else ""
        if render_card:
            group.append(render_card(card, facts, select))
            continue
        group.append(
            f'<li><h3><a href="{url}">{name}</a></h3>'
            f'{fact_line}'
            f'<p class="sku">SKU {escape(card["id"])}</p>{select}</li>'
        )

    criteria = " · ".join(condition for condition in conditions if condition)
    details = f"<p>{escape(criteria)}</p>" if criteria else ""
    note = " ".join(notes)
    narration = f"<p>{escape(note)}</p>" if note else ""
    results = f'<ul class="cards">{"".join(cards)}</ul>' if cards else ""
    if secondary:
        results += (f'<section data-secondary-offer="{separate_id}"><h2>{escape(section_title)}</h2>'
                    f'<ul class="cards">{"".join(secondary)}</ul></section>')
    alternatives = ""
    if result.get("suggestions"):
        links = "".join(
            f'<li><a href="{escape(card["url"], quote=True)}">{escape(product_label(card))}</a>'
            f' · SKU {escape(card["id"])}{select_offer(card["id"])}</li>'
            for card in result["suggestions"]
        )
        heading = "Другие товары с тем же коротким названием" if cards else "Уточните название"
        if result.get("catalog_title_hint"):
            heading = "Похожие названия в каталоге · проверьте условия предложения"
        heading = result.get("edition_question", heading)
        alternatives = f'<h3>{heading}</h3><ul>{links}</ul>'
        if cards or len(result["suggestions"]) > 4:
            alternatives = f'<details><summary>{heading}</summary><ul>{links}</ul></details>'
    question = result.get("offer_question")
    if question and "recommendation" in result and not result.get("clarification"):
        sections = []
        for group in question["groups"]:
            rows = [f'<li>{escape(product_label(c))} · SKU {escape(c["id"])}{select_offer(c["id"])}</li>'
                    for c in group["cards"]]
            more = ""
            if len(rows) > 4:
                more = (f'<details><summary>Ещё {len(rows) - 4} предложений</summary>'
                        f'<ol start="5">{"".join(rows[4:])}</ol></details>')
            shown = f" · первые 4 из {group['total']}" if group['total'] > 4 else ""
            sections.append(f'<details><summary>{escape(group["value"])}{shown}</summary>'
                            f'<ol>{"".join(rows[:4])}</ol>{more}</details>')
        alternatives += f'<section><h3>Уточните поставку · {escape(question["label"])}</h3>{"".join(sections)}</section>'
    variants = result.get("variant_picker", [])
    if variants:
        rows = "".join(
            f'<li><a href="{escape(c["url"],quote=True)}">{escape(product_label(c))}</a> · SKU {escape(c["id"])}{select_offer(c["id"])}</li>'
            for c in variants
        )
        alternatives += (
            '<details><summary>Какой вариант вам нужен?</summary>'
            '<label>Введите редакцию, тему курса или часть артикула '
            '<input type="search" oninput="for(const row of this.closest(&quot;details&quot;).querySelectorAll(&quot;li&quot;))'
            ' row.hidden=!row.textContent.toLowerCase().includes(this.value.toLowerCase())"></label>'
            f'<ul>{rows}</ul></details>'
        )
    status = STATUS[result["status"]]
    if not cards and (result.get("catalog_title_hint") or variants):
        status = "Найдены похожие названия. Выберите предложение и проверьте его условия."
    if result.get("edition_question"):
        status = "В каталоге есть несколько вариантов подписки." if len(result["suggestions"]) > 1 else "В каталоге есть вариант подписки."
    return (
        f'<section><h2>{escape(target)}</h2>{target_link}{details}'
        f'<p class="status">{status}</p>{narration}{results}{alternatives}</section>'
    )


def page(query="", result=None, message="", extra="", parent_id=""):
    notice = f'<p role="alert">{escape(message)}</p>' if message else ""
    content = format_result(result, parent_id) if result is not None else ""
    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Умный поиск</title>
<style>
* {{ box-sizing: border-box }}
body {{
  margin: 0; background: #f3f5f7; color: #172f39;
  font: 1rem/1.5 system-ui, sans-serif;
}}
main {{ max-width: 62rem; margin: auto; padding: 3rem 1.25rem }}
h1 {{ font-size: clamp(2rem, 5vw, 3.2rem); margin: 0 0 1.5rem }}
h2 {{ line-height: 1.2; margin-bottom: .35rem }}
h3 {{ font-size: 1.04rem; margin: 0 0 .45rem }}
label {{ display: block; font-weight: 650; margin-bottom: .35rem }}
.field {{ display: flex; flex-wrap: wrap; gap: .55rem }}
input, button {{ font: inherit; border-radius: .6rem; padding: .65rem .85rem }}
input {{ flex: 1 1 17rem; min-width: 0; border: 1px solid #6b828a }}
button {{ border: 1px solid #164d55; background: #164d55; color: white; cursor: pointer }}
a {{ color: #115b65; overflow-wrap: anywhere }}
section {{ margin-top: 2rem }}
.status {{ font-weight: 650 }}
.cards {{
  display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 22rem), 1fr));
  gap: .85rem; list-style: none; padding: 0;
}}
.cards li {{ background: white; border: 1px solid #d5e0e4; border-radius: .8rem; padding: 1rem }}
.addon-cards li {{ border-top: 3px solid #397c77 }}
.addon-cards h3 a {{ text-underline-offset: .18em }}
.addon-cards li {{ min-width: 0 }}
.other-models {{ margin-top: .75rem }}
.other-models summary {{ cursor: pointer; color: #115b65 }}
.model-select select {{ display: block; width: 100%; max-width: 100%; margin: .35rem 0; padding: .4rem;
  font: inherit; border: 1px solid #6b828a; border-radius: .4rem; background: white }}
.model-facts {{ font-size: .9rem; color: #475f68 }}
.addon-select {{ margin-top: .55rem }}
.addon-select button {{ background: white; color: #115b65; border-color: #bacccc;
  padding: .3rem .55rem; font-size: .88rem }}
.addon-variants {{ display: flex; flex-wrap: wrap; gap: .65rem; margin-top: .65rem }}
.addon-variant {{ border: 1px solid #d5e0e4; border-radius: .45rem; padding: .35rem .5rem }}
.addon-variant>a {{ display: inline-flex; align-items: center; gap: .4rem }}
.addon-variant i {{ width: .8rem; height: .8rem; border: 1px solid #0003; border-radius: 50% }}
.cards p {{ margin: .25rem 0 }}
.sku {{ color: #475f68; font-size: .9rem }}
</style>
</head>
<body><main>
<h1>Умный поиск</h1>
<form action="/search" method="post">
<label for="query">Что вы ищете?</label>
<div class="field">
<input type="hidden" name="request_id" value="{uuid4().hex}">
<input id="query" name="query" type="search" value="{escape(query, quote=True)}"
       maxlength="{MAX_QUERY}" required placeholder="Например, Astra Linux">
<button>Найти</button>
</div>
</form>
{notice}{content}{extra}
</main></body></html>""".encode()


def read_event(journal, request_id):
    return journal.execute(
        "SELECT query, result_json FROM search_events WHERE request_id = ?", (request_id,)
    ).fetchone()


def insert_result(journal, request_id, query, result):
    return journal.execute(
        """INSERT INTO search_events VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(request_id) DO NOTHING""",
        (
            request_id, datetime.now(timezone.utc).isoformat(), query,
            json.dumps(result["interpretation"], ensure_ascii=False),
            json.dumps([card["id"] for card in result["results"]]),
            result["status"], json.dumps(result, ensure_ascii=False),
        ),
    ).rowcount


def save_result(journal, catalog, request_id, query, engine=search):
    existing = read_event(journal, request_id)
    if existing is None:
        result = engine(catalog, query)
        # A concurrent replay can finish first. Its committed result wins.
        with journal:
            insert_result(journal, request_id, query, result)
        existing = read_event(journal, request_id)
    return existing[0] == query


class SearchHandler(BaseHTTPRequestHandler):
    engine = staticmethod(search)
    load_result = staticmethod(read_event)

    render_page = staticmethod(page)

    def send_page(self, status, **values):
        body = self.render_page(**values)
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlsplit(self.path)
        if path.path != "/":
            self.send_error(404)
            return
        request_id = parse_qs(path.query).get("result", [""])[0]
        if not request_id:
            self.send_page(200)
            return
        if not REQUEST_ID.fullmatch(request_id):
            self.send_error(404)
            return
        try:
            with closing(sqlite3.connect(self.server.journal)) as journal:
                row = self.load_result(journal, request_id)
        except sqlite3.Error:
            self.send_page(503, message="Журнал временно недоступен. Повторите попытку.")
            return
        if row is None:
            self.send_error(404)
            return
        self.result_id = request_id
        self.send_page(200, query=row[0], result=json.loads(row[1]))

    def read_form(self):
        size = self.headers.get("Content-Length", "")
        if not size.isdecimal() or len(size) > 4 or int(size) > 4096:
            self.send_error(400)
            return
        try:
            return parse_qs(self.rfile.read(int(size)).decode("utf-8"), max_num_fields=6)
        except ValueError:
            self.send_error(400)

    def do_POST(self):
        if self.path != "/search":
            self.send_error(404)
            return
        form = self.read_form()
        if form is None:
            return

        query = form.get("query", [""])[0].strip()
        request_id = form.get("request_id", [""])[0]
        if not 1 <= len(query) <= MAX_QUERY or not REQUEST_ID.fullmatch(request_id):
            self.send_page(400, message=f"Введите запрос до {MAX_QUERY} символов.")
            return

        self.submit_query(query, request_id)

    def submit_query(self, query, request_id):
        try:
            with closing(sqlite3.connect(self.server.journal)) as journal:
                with closing(sqlite3.connect(self.server.catalog_uri, uri=True)) as catalog:
                    same_query = save_result(journal, catalog, request_id, query, self.engine)
        except sqlite3.Error:
            self.send_page(503, query=query, message="Поиск временно недоступен. Повторите попытку.")
            return
        if not same_query:
            self.send_page(409, query=query, message="Форма устарела. Отправьте запрос ещё раз.")
            return

        self.redirect_result(request_id)

    def redirect_result(self, request_id):
        self.send_response(303)
        self.send_header("Location", f"/?result={request_id}")
        self.end_headers()


def main(handler=SearchHandler, schema=(), description=__doc__):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("journal", type=Path)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    catalog = args.catalog.resolve()
    journal = args.journal.resolve()
    if journal == catalog or (journal.exists() and journal.samefile(catalog)):
        parser.error("Use a separate file for the journal.")

    with closing(sqlite3.connect(catalog.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("SELECT id FROM offers LIMIT 1").fetchone()
    journal.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(journal)) as db:
        with db:
            db.execute(SCHEMA)
            for statement in schema:
                db.execute(statement)

    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        server.journal = journal
        server.catalog_uri = catalog.as_uri() + "?mode=ro"
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()

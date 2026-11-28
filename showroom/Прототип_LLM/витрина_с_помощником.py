"""Run the local catalogue showroom and the full-snapshot advisor in one window."""
from contextlib import closing
from html import escape
from pathlib import Path
from functools import lru_cache, partial
import json
import logging
import os
import sqlite3
import sys
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Репозиторий"))
import advisor_speech
from storefront import StorefrontHandler, storefront_page, storefront_shell
from web_c import CHOICES_SCHEMA, SELECTION_SCHEMA, UPGRADE_SCHEMA, active_result, main
from web_b import REQUEST_ID, insert_result, read_event
from search_b import EXPLICIT_ID
from search_c import search
from night_demo import advisor_addons, customer, option_card
from night_inventory import target_specs
from night_policy import buyer_query, unnamed_renewal, unrelated_short_name, analyze, literal_needs, needs_for, norm, plain_family_query, price_limit, recover_unrecognized_name
from showroom_provider import ShowroomProvider
from advisor_dialog import DIALOG_SCHEMA, DialogLimit, read_dialog, start_dialog

VOICE_SCRIPT = (Path(__file__).resolve().parents[1] / "Репозиторий/advisor_voice.js").read_text(encoding="utf-8")

EXAMPLES = {
    "access": ("Удалённый доступ", "Ищем программу для доступа к рабочим компьютерам"),
    "renewal": ("Продление антивируса", "Kaspersky Small Office Security, 5 компьютеров, на год. Продолжить пользоваться, текущий ключ скоро кончается."),
    "office": ("Office в пределах бюджета", "Office для дома и бизнеса 2024 до 35000 рублей"),
}
LIMITS = {"q": 1000, "first": 400, "second": 400, "reply": 400, "sku": 32, "dialog": 32}
ADVISOR_SCHEMA = """
CREATE TABLE IF NOT EXISTS advisor_events (
    event_id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    source TEXT NOT NULL,
    provider_status TEXT NOT NULL,
    action TEXT NOT NULL,
    items TEXT NOT NULL,
    selected_sku TEXT
)
"""


def advisor_page(params, catalog_uri, message="", *, provider=None, trace=None,
                 save_selection=None, save_dialog=None, stored=None):
    query = params.get("q", "")
    answer = ""
    if query and not message:
        with closing(sqlite3.connect(catalog_uri, uri=True)) as catalog:
            catalog.row_factory = sqlite3.Row
            if stored:
                result_id, result = stored
                card = result["results"][0]
                heading = f'Дополнения для SKU {card["id"]}'
                answer = option_card(catalog, card, query, None, False, None)
                answer += advisor_addons(catalog, result, result_id, heading)
                if result.get("recommendation", {}).get("status") not in {"options", "shown"}:
                    answer += '<p>К выбранному товару пока нет проверенных дополнений.</p>'
            else:
                answer = customer(catalog, params, embedded=True, provider=provider, trace=trace,
                                  save_selection=save_selection, save_dialog=save_dialog, target_for=result_target)
    question = (f'<form method="post" action="/assist" class="advisor-search"><label for="task">Что нужно подобрать?</label>'
                f'<textarea id="task" name="q" required maxlength="1000" rows="2" '
                f'placeholder="Например, нужен удалённый доступ для сотрудников">{escape(query)}</textarea>'
                '<button class="primary">Подобрать</button></form>')
    header_search = ""
    if query:
        header_search = (f'<form class="search" action="/assist" method="post">'
                         f'<input type="search" name="q" aria-label="Описание задачи" maxlength="1000" required value="{escape(query)}">'
                         '<button aria-label="Подобрать"><span class="lens" aria-hidden="true"></span></button></form>')
        question = ""
    examples = ""
    if not query:
        links = "".join(f'<a href="/assist?example={key}">{escape(label)}</a>' for key,(label,_) in EXAMPLES.items())
        examples = f'<nav class="advisor-examples" aria-label="Примеры задач">{links}</nav>'
    replies = params.get("turns", [params[k] for k in ("first", "second", "reply") if params.get(k)])
    history = ""
    if replies:
        history += f'<p class="consult-history">Ваше уточнение · {escape(replies[-1])}</p>'
    if len(replies) > 1:
        previous = "".join(f"<li>{escape(text)}</li>" for text in replies[:-1])
        history += f'<details class="consult-history"><summary>Предыдущие уточнения</summary><ol>{previous}</ol></details>'
    content = (f'<div class="advisor"><a href="/">← Поиск по каталогу</a><h1>Помощник по подбору</h1>'
               f'<p class="snapshot">Демонстрационный каталог · цены по снимку на 25 ноября 2026</p>{question}{examples}'
               f'{history}{answer}</div><script data-transcribe="{int(advisor_speech.READY)}">{VOICE_SCRIPT}</script>')
    return storefront_shell(content, header_search, notice=f'<p role="alert">{escape(message)}</p>' if message else "")


@lru_cache(maxsize=1)
def target_links():
    scopes = {"group_id=?": ("group_id",), "vendor_url=?": ("vendor_url",),
              "vendor_url=? and category_id=?": ("vendor_url","category_id")}
    labels = {"group_id=?":"Семейство в магазине", "vendor_url=?":"Страница производителя",
              "vendor_url=? and category_id=?":"Категория в магазине"}
    verified = []
    for case in target_specs():
        scope, url = case["scope_filter"], case["expected_url"]
        parsed = urlsplit(url)
        if scope in scopes and parsed.scheme=="https" and parsed.netloc=="store.softline.ru":
            verified.append((scopes[scope], tuple(case["scope_params"]), url, labels[scope]))
    return verified


def result_target(db, cards):
    ids = [card["id"] for card in cards]
    if not ids:
        return None
    db.row_factory = sqlite3.Row
    marks = ",".join("?" for _ in ids)
    rows = {row["id"]: row for row in db.execute(f"SELECT id,group_id,vendor_url,category_id FROM offers WHERE available=1 AND id IN ({marks})", ids)}
    if len(rows)!=len(set(ids)):
        return None
    links = []
    for columns,values,url,label in target_links():
        if tuple(rows[ids[0]][key] for key in columns)!=values:
            continue
        shared = all(tuple(row[key] for key in columns)==values for row in rows.values())
        links.append((url,label if shared else f"{label} · первое предложение"))
    return links[0] if len(links)==1 else None


def showroom_search(db, query):
    query = buyer_query(query)
    family_query = plain_family_query(query)
    return search(db, family_query or query, recommendation_query=query)


class LocalHandler(StorefrontHandler):
    engine = staticmethod(showroom_search)
    provider = None
    render_page = staticmethod(partial(storefront_page, advisor=True))

    @staticmethod
    def load_result(journal, request_id):
        row = active_result(journal, request_id)
        if row and json.loads(row[1]).get("advisor_selection"):
            return None
        return row

    def send_page(self, status, **values):
        result = values.get("result")
        if result and result.get("results"):
            with closing(sqlite3.connect(self.server.catalog_uri, uri=True)) as db:
                result["catalog_target"] = result_target(db,result["results"])
        super().send_page(status, **values)

    def submit_query(self, query, request_id):
        if EXPLICIT_ID.search(query) and price_limit(norm(query)):
            return self.advisor({"q": query})
        from purchase_capabilities import capability
        if capability(query):
            return self.advisor({"q": query})
        corrected = buyer_query(query)
        if unrelated_short_name(corrected):
            return self.advisor({"q": query})
        reading = analyze(corrected)
        if not reading.family:
            recovered = recover_unrecognized_name(corrected)
            if recovered != corrected:
                reading = analyze(recovered)
                if reading.family and reading.explicit_original:
                    return self.advisor({"q": query})
        if not reading.explicit_original:
            if reading.family:
                needs_advice = bool(reading.role or reading.ask or reading.variant or reading.attrs.get("platform")
                                    or reading.attrs.get("price_limit")
                                    or reading.attrs.get("comparison") or reading.attrs.get("operating_system")
                                    or reading.attrs.get("no_token") or reading.attrs.get("version")
                                    or reading.attrs.get("year") or reading.attrs.get("scanner_version"))
            else:
                needs_advice = bool(unnamed_renewal(norm(query)) or literal_needs(norm(query)) or needs_for(norm(query), expand=True, use_cache=True))
            if needs_advice:
                return self.advisor({"q": query})
        super().submit_query(query, request_id)

    def save_advisor_selection(self, query, result):
        result = {**result, "advisor_selection": True}
        request_id = uuid4().hex
        with closing(sqlite3.connect(self.server.journal)) as journal, journal:
            if not insert_result(journal, request_id, query, result):
                raise sqlite3.IntegrityError("Selection ID already exists")
        return request_id

    def advisor(self, params, *, stored=None, message=""):
        trace = {}
        try:
            body = advisor_page(params, self.server.catalog_uri, message, provider=self.provider, trace=trace,
                                save_selection=self.save_advisor_selection,
                                save_dialog=partial(start_dialog, self.server.journal), stored=stored)
            status = 200
        except (OSError, ValueError, LookupError, sqlite3.Error) as exc:
            logging.warning("Local advisor unavailable (%s)", type(exc).__name__)
            body = advisor_page(params, self.server.catalog_uri, "Подбор временно недоступен. Повторите запрос или откройте поиск по каталогу.")
            status = 503
        if trace:
            try:
                with closing(sqlite3.connect(self.server.journal)) as journal, journal:
                    journal.execute(
                        "INSERT INTO advisor_events (source,provider_status,action,items,selected_sku) VALUES (?,?,?,?,?)",
                        (trace["source"], trace["provider_status"], trace["action"],
                         json.dumps(trace["items"]), trace["selected"]),
                    )
            except sqlite3.Error as exc:
                logging.warning("Advisor journal unavailable (%s)", type(exc).__name__)
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlsplit(self.path)
        if path.path != "/assist":
            return super().do_GET()
        try:
            args = parse_qs(path.query, keep_blank_values=True, max_num_fields=1)
        except ValueError:
            return self.send_error(400)
        if not args:
            return self.advisor({})
        if result_id := args.get("result", [""])[0]:
            if not REQUEST_ID.fullmatch(result_id):
                return self.send_error(404)
            try:
                with closing(sqlite3.connect(self.server.journal)) as journal:
                    row = read_event(journal, result_id)
            except sqlite3.Error:
                return self.send_error(503)
            if row:
                result = json.loads(row[1])
                if result.get("advisor_selection"):
                    return self.advisor({"q": row[0]}, stored=(result_id, result))
            return self.send_error(404)
        key = args.get("example", [""])[0]
        if key not in EXAMPLES:
            return self.send_error(400)
        self.advisor({"q": EXAMPLES[key][1]})

    def do_POST(self):
        if self.path == "/assist/transcribe":
            return advisor_speech.transcribe(self)
        if self.path != "/assist":
            return super().do_POST()
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or len(length)>5 or int(length)>20000:
            return self.send_error(400)
        try:
            raw = parse_qs(self.rfile.read(int(length)).decode(), max_num_fields=len(LIMITS), strict_parsing=True, keep_blank_values=True)
        except (UnicodeError, ValueError):
            return self.send_error(400)
        if set(raw) == {"parent_id", "sku"}:
            return self.handle_selection(raw, advisor=True)
        if set(raw) == {"query", "request_id"} and all(len(v) == 1 for v in raw.values()):
            query = raw["query"][0].strip()
            if len(query) > LIMITS["q"]:
                return self.send_error(400)
            return self.advisor({"q":query} if query else {})
        if any(k not in LIMITS or len(v)!=1 or len(v[0])>LIMITS[k] for k,v in raw.items()):
            return self.send_error(400)
        params = {k:v[0].strip() for k,v in raw.items()}
        if "dialog" in params:
            if (set(params) not in ({"dialog", "reply"}, {"dialog", "sku"})
                    or not REQUEST_ID.fullmatch(params["dialog"])
                    or ("reply" in params and not params["reply"])
                    or ("sku" in params and not params["sku"].isdecimal())):
                return self.send_error(400)
            try:
                context = read_dialog(self.server.journal, params["dialog"], params.get("reply"))
            except DialogLimit:
                return self.advisor({}, message="Вы достигли предела уточнений. Начните новый поиск и укажите действующие условия.")
            except sqlite3.Error:
                return self.send_error(503)
            if context is None:
                return self.send_error(404)
            if "sku" in params:
                context["sku"] = params["sku"]
            return self.advisor(context)
        if not params.get("q") or ("sku" in params and not params["sku"].isdecimal()):
            return self.send_error(400)
        self.advisor(params)


if __name__ == "__main__":
    limit = int(os.environ.get("IIK_SHOWROOM_MODEL_CALLS", "0"))
    if limit:
        folder = Path(__file__).resolve().parents[1] / "_данные/витрина-softline/model-usage"
        state = os.environ.get("STATE_DIRECTORY")
        if state:
            folder = Path(state) / "model-usage"
        LocalHandler.provider = ShowroomProvider(folder, limit, wait=10.0 if state else 3.0)
    main(LocalHandler,(CHOICES_SCHEMA,SELECTION_SCHEMA,UPGRADE_SCHEMA,ADVISOR_SCHEMA,DIALOG_SCHEMA),__doc__)

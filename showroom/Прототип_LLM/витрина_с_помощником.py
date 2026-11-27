"""Run the local catalogue showroom and the full-snapshot advisor in one window."""
from contextlib import closing
from html import escape
from pathlib import Path
from functools import lru_cache, partial
import logging
import os
import sqlite3
import sys
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Репозиторий"))
from storefront import StorefrontHandler, storefront_page, storefront_shell
from web_c import CHOICES_SCHEMA, SELECTION_SCHEMA, UPGRADE_SCHEMA, main
from night_demo import customer
from night_inventory import target_specs
from night_policy import analyze, needs_for, norm
from showroom_provider import ShowroomProvider

EXAMPLES = {
    "access": ("Удалённый доступ", "Ищем программу для доступа к рабочим компьютерам"),
    "renewal": ("Продление антивируса", "Kaspersky Small Office Security, 5 компьютеров, на год. Продолжить пользоваться, текущий ключ скоро кончается."),
    "office": ("Office в пределах бюджета", "Office для дома и бизнеса 2024 до 35000 рублей"),
}
LIMITS = {"q": 1000, "first": 400, "second": 400, "reply": 400, "sku": 32}


def advisor_page(params, catalog_uri, message="", *, provider=None):
    query = params.get("q", "")
    answer = ""
    if query and not message:
        with closing(sqlite3.connect(catalog_uri, uri=True)) as catalog:
            catalog.row_factory = sqlite3.Row
            answer = customer(catalog, params, embedded=True, provider=provider)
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
    replies = [params[k] for k in ("first","second","reply") if k in params]
    history = (f'<p class="consult-history">Ваше уточнение · {escape(" · ".join(replies))}</p>' if replies else "")
    content = (f'<div class="advisor"><a href="/">← Поиск по каталогу</a><h1>Помощник по подбору</h1>'
               f'<p class="snapshot">Демонстрационный каталог · цены по снимку на 25 ноября 2026</p>{question}{examples}'
               f'{history}{answer}</div>')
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


class LocalHandler(StorefrontHandler):
    provider = None
    render_page = staticmethod(partial(storefront_page, advisor=True))

    def send_page(self, status, **values):
        result = values.get("result")
        if result and result.get("results"):
            with closing(sqlite3.connect(self.server.catalog_uri, uri=True)) as db:
                result["catalog_target"] = result_target(db,result["results"])
        super().send_page(status, **values)

    def submit_query(self, query, request_id):
        reading = analyze(query)
        if not reading.explicit_original:
            if reading.family:
                needs_advice = bool(reading.role or reading.ask or reading.attrs.get("price_limit")
                                    or reading.attrs.get("comparison"))
            else:
                needs_advice = bool(needs_for(norm(query), expand=True, use_cache=True))
            if needs_advice:
                return self.advisor({"q": query})
        super().submit_query(query, request_id)

    def advisor(self, params):
        try:
            body = advisor_page(params, self.server.catalog_uri, provider=self.provider)
            status = 200
        except (OSError, ValueError, LookupError, sqlite3.Error) as exc:
            logging.warning("Local advisor unavailable (%s)", type(exc).__name__)
            body = advisor_page(params, self.server.catalog_uri, "Подбор временно недоступен. Повторите запрос или откройте поиск по каталогу.")
            status = 503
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
        key = args.get("example", [""])[0]
        if key not in EXAMPLES:
            return self.send_error(400)
        self.advisor({"q": EXAMPLES[key][1]})

    def do_POST(self):
        if self.path != "/assist":
            return super().do_POST()
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or len(length)>5 or int(length)>20000:
            return self.send_error(400)
        try:
            raw = parse_qs(self.rfile.read(int(length)).decode(), max_num_fields=len(LIMITS), strict_parsing=True, keep_blank_values=True)
        except (UnicodeError, ValueError):
            return self.send_error(400)
        if set(raw) == {"query", "request_id"} and all(len(v) == 1 for v in raw.values()):
            query = raw["query"][0].strip()
            if len(query) > LIMITS["q"]:
                return self.send_error(400)
            return self.advisor({"q":query} if query else {})
        if any(k not in LIMITS or len(v)!=1 or len(v[0])>LIMITS[k] for k,v in raw.items()):
            return self.send_error(400)
        params = {k:v[0].strip() for k,v in raw.items()}
        if not params.get("q") or ("sku" in params and not params["sku"].isdecimal()):
            return self.send_error(400)
        self.advisor(params)


if __name__ == "__main__":
    limit = int(os.environ.get("IIK_SHOWROOM_MODEL_CALLS", "0"))
    if limit:
        folder = Path(__file__).resolve().parents[1] / "_данные/витрина-softline/model-usage"
        LocalHandler.provider = ShowroomProvider(folder, limit)
    main(LocalHandler,(CHOICES_SCHEMA,SELECTION_SCHEMA,UPGRADE_SCHEMA),__doc__)

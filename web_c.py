"""Serve Search C with one optional, persistent role clarification."""

import json
import sqlite3
from contextlib import closing
from hmac import compare_digest
from html import escape
from uuid import uuid4

from search_c import ROLE_OPTIONS, recommendation, role_results, search, shown_ids
from web_b import REQUEST_ID, SearchHandler, insert_result, main, read_event


CHOICES_SCHEMA = """
CREATE TABLE IF NOT EXISTS search_choices (
    parent_id TEXT PRIMARY KEY REFERENCES search_events(request_id),
    request_id TEXT UNIQUE NOT NULL REFERENCES search_events(request_id),
    changed_field TEXT NOT NULL CHECK (changed_field = 'role'),
    choice TEXT NOT NULL CHECK (choice IN ('full', 'support'))
)
"""


def saved_choice(journal, parent_id):
    return journal.execute(
        "SELECT request_id, choice FROM search_choices WHERE parent_id = ?", (parent_id,),
    ).fetchone()


def active_result(journal, request_id):
    chosen = saved_choice(journal, request_id)
    return read_event(journal, chosen[0] if chosen else request_id)


def choose(journal, catalog, parent_id, token, option):
    # Commit the resulting event and its link to the original search together.
    with journal:
        journal.execute("BEGIN IMMEDIATE")
        original = read_event(journal, parent_id)
        if original is None:
            return 404, None
        query, raw_result = original
        result = json.loads(raw_result)
        question = result.get("clarification")
        if question is None or not compare_digest(question["token"], token):
            return 404, None
        if option not in question["branches"]:
            return 400, None

        chosen = saved_choice(journal, parent_id)
        if chosen:
            return (303, chosen[0]) if option == chosen[1] else (409, None)

        branches = role_results(catalog, result)
        if {key: shown_ids(branch) for key, branch in branches.items()} != question["branches"]:
            return 409, None

        selected = branches[option]
        selected["recommendation"] = recommendation(catalog, selected)
        request_id = uuid4().hex
        if not insert_result(journal, request_id, query, selected):
            raise sqlite3.IntegrityError("Clarification ID already exists")
        journal.execute(
            "INSERT INTO search_choices VALUES (?, ?, 'role', ?)", (parent_id, request_id, option),
        )
        return 303, request_id


def extra_content(result, parent_id):
    question = result.get("clarification")
    if question:
        buttons = "".join(
            f'<button name="choice" value="{option}">{escape(ROLE_OPTIONS[option])}</button>'
            for option in question["branches"]
        )
        return f"""<section aria-labelledby="role-question">
<h2 id="role-question">Что нужно для рабочей станции?</h2>
<form action="/clarify" method="post" class="field">
<input type="hidden" name="parent_id" value="{escape(parent_id)}">
<input type="hidden" name="token" value="{escape(question["token"])}">
{buttons}
</form></section>"""

    related = result.get("recommendation") or {}
    if related.get("status") != "shown":
        return ""
    card = related["card"]
    return f"""<section aria-labelledby="recommendation-title">
<h2 id="recommendation-title">Дополнение к SKU {escape(related["base_id"])}</h2>
<h3><a href="{escape(card["url"])}">{escape(card["name"])}</a></h3>
<p class="sku">SKU {escape(card["id"])} · доступен по срезу каталога</p>
<p>{escape(related["reason"])}</p>
<p>{escape(related["condition"])}</p>
<p><a href="{escape(related["source"])}">Матрица совместимости производителя</a></p>
</section>"""


class CHandler(SearchHandler):
    engine = staticmethod(search)
    load_result = staticmethod(active_result)

    def send_page(self, status, **values):
        result = values.get("result")
        if result is not None:
            values["extra"] = extra_content(result, self.result_id)
        super().send_page(status, **values)

    def do_POST(self):
        if self.path != "/clarify":
            super().do_POST()
            return
        form = self.read_form()
        if form is None:
            return
        if set(form) != {"parent_id", "token", "choice"} or any(len(value) != 1 for value in form.values()):
            self.send_error(400)
            return
        parent_id, token, option = (form[key][0] for key in ("parent_id", "token", "choice"))
        if not REQUEST_ID.fullmatch(parent_id) or not REQUEST_ID.fullmatch(token):
            self.send_error(400)
            return

        try:
            with closing(sqlite3.connect(self.server.journal)) as journal:
                journal.execute("PRAGMA foreign_keys=ON")
                with closing(sqlite3.connect(self.server.catalog_uri, uri=True)) as catalog:
                    status, request_id = choose(journal, catalog, parent_id, token, option)
                if status in (400, 409):
                    query, raw_result = active_result(journal, parent_id)
        except sqlite3.Error:
            self.send_page(503, message="Поиск временно недоступен. Повторите попытку.")
            return
        if status == 303:
            self.redirect_result(request_id)
        elif status == 404:
            self.send_error(404)
        else:
            self.result_id = parent_id
            message = "Этот ответ недоступен. Сохранённая выдача показана ниже."
            self.send_page(status, query=query, result=json.loads(raw_result), message=message)


if __name__ == "__main__":
    main(CHandler, (CHOICES_SCHEMA,), __doc__)

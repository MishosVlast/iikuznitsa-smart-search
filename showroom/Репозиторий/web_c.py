"""Serve Search C with persistent role and upgrade clarification."""

import json
import re
import sqlite3
from contextlib import closing
from hmac import compare_digest
from html import escape
from uuid import uuid4

from nested_addons import enabled
from product_labels import apply_catalog_labels, product_label
from workflow_addons import variant_label
from upgrade_search import LICENSE_MODELS
from search_c import ROLE_OPTIONS, answer_upgrade, card_group, recommendation, role_results, search, shown_ids
from web_b import REQUEST_ID, SearchHandler, insert_result, main, read_event


SWITCH_PICKER = """<script>
for (const group of document.querySelectorAll('[data-switch-options]')) {
    const variants = Array.from(group.children);
    const label = document.createElement('label');
    label.textContent = 'Выберите модель ';
    const select = document.createElement('select');
    variants.forEach((variant, index) => {
        const link = variant.querySelector('a');
        const model = link.dataset.productLabel || link.textContent;
        select.add(new Option(model, String(index)));
        const name = document.createElement('p');
        name.className = 'variant-model';
        name.textContent = model;
        link.before(name);
        link.textContent = 'Открыть товар в магазине';
        link.setAttribute('aria-label', 'Открыть в магазине: ' + model);
        const button = variant.querySelector('button');
        if (button) button.textContent = 'Посмотреть дополнения';
    });
    function update() {
        variants.forEach((variant, index) => { variant.hidden = index !== select.selectedIndex; });
    }
    label.append(select);
    group.before(label);
    select.addEventListener('change', update);
    update();
}
</script>"""


CHOICES_SCHEMA = """
CREATE TABLE IF NOT EXISTS search_choices (
    parent_id TEXT PRIMARY KEY REFERENCES search_events(request_id),
    request_id TEXT UNIQUE NOT NULL REFERENCES search_events(request_id),
    changed_field TEXT NOT NULL CHECK (changed_field = 'role'),
    choice TEXT NOT NULL CHECK (choice IN ('full', 'support'))
)
"""


UPGRADE_SCHEMA = """
CREATE TABLE IF NOT EXISTS upgrade_answers (
    parent_id TEXT PRIMARY KEY REFERENCES search_events(request_id),
    request_id TEXT UNIQUE NOT NULL REFERENCES search_events(request_id),
    source TEXT NOT NULL,
    destination TEXT NOT NULL
)
"""


SELECTION_SCHEMA = """
CREATE TABLE IF NOT EXISTS offer_selections (
    parent_id TEXT NOT NULL REFERENCES search_events(request_id),
    sku TEXT NOT NULL,
    request_id TEXT UNIQUE NOT NULL REFERENCES search_events(request_id),
    PRIMARY KEY(parent_id, sku)
)
"""


def select_offer(journal, catalog, parent_id, sku, *, advisor=False):
    with journal:
        journal.execute("BEGIN IMMEDIATE")
        chosen = saved_choice(journal, parent_id)
        source_id = chosen[0] if chosen else parent_id
        event = read_event(journal, source_id)
        if event is None:
            return 404, None
        result = json.loads(event[1])
        if bool(result.get("advisor_selection")) != advisor:
            return 404, None
        prior = journal.execute("SELECT request_id FROM offer_selections WHERE parent_id=? AND sku=?",
                                (source_id, sku)).fetchone()
        if prior:
            return 303, prior[0]
        cards = [c for key in ("results", "suggestions", "variant_picker") for c in result.get(key, [])]
        for group in (result.get("offer_question") or {}).get("groups", []):
            cards.extend(group["cards"])
        related = result.get("recommendation") or {}
        additions = list(related.get("choices", []))
        if related.get("status") == "shown":
            additions.append(related["card"])
        path = result.get("addon_path", [])
        model_ids = {model["id"] for card in additions for model in card.get("other_models", [])}
        if sku in model_ids or any(card["id"] == sku for card in additions):
            base_id = related["base_id"]
            path = [*path, base_id]
        elif not any(card["id"] == sku for card in cards):
            return 400, None
        if sku in path:
            return 400, None
        selected = search(catalog, sku, recommendation_query=event[0], exclude_addon_ids=path)
        if path:
            options = selected.get("recommendation", {}).get("choices", [])
            seen_ids = {c["id"] for c in additions}
            seen_groups = {card_group(c) for c in options if c["id"] in seen_ids}
            options.sort(key=lambda c: not c.get("direct_complement") and card_group(c) in seen_groups)
            selected["addon_path"] = path
            selected["previous_result"] = source_id
        if shown_ids(selected) != [sku]:
            return 409, None
        if advisor:
            selected["advisor_selection"] = True
        request_id = uuid4().hex
        if not insert_result(journal, request_id, event[0], selected):
            raise sqlite3.IntegrityError("Selection ID already exists")
        journal.execute("INSERT INTO offer_selections VALUES (?, ?, ?)", (source_id, sku, request_id))
        return 303, request_id


def saved_choice(journal, parent_id):
    return journal.execute(
        "SELECT request_id, choice FROM search_choices WHERE parent_id = ? UNION ALL "
        "SELECT request_id, NULL FROM upgrade_answers WHERE parent_id = ?", (parent_id, parent_id),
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
        if question.get("kind") == "upgrade":
            if not isinstance(option, tuple):
                return 400, None
            if len(option) == 2:
                option = (*option, "", "")
            option = (*option[:2], option[2] or question.get("license_model", ""), option[3] or question.get("seats", ""))
            prior = journal.execute("SELECT request_id, source, destination FROM upgrade_answers WHERE parent_id=?",
                                    (parent_id,)).fetchone()
            if prior:
                intent = json.loads(read_event(journal, prior[0])[1])["interpretation"]
                previous = (*prior[1:], intent.get("license_model", ""), intent.get("seats", ""))
                return (303, prior[0]) if previous == option else (409, None)
            selected = answer_upgrade(catalog, question, *option)
            if selected is None:
                return 400, None
            request_id = uuid4().hex
            if not insert_result(journal, request_id, selected["interpretation"]["target"], selected):
                raise sqlite3.IntegrityError("Clarification ID already exists")
            journal.execute("INSERT INTO upgrade_answers VALUES (?, ?, ?, ?)", (parent_id, request_id, *option[:2]))
            return 303, request_id
        if option not in question["branches"]:
            return 400, None

        chosen = saved_choice(journal, parent_id)
        if chosen:
            return (303, chosen[0]) if option == chosen[1] else (409, None)

        branches = role_results(catalog, result)
        if {key: shown_ids(branch) for key, branch in branches.items()} != question["branches"]:
            return 409, None

        selected = branches[option]
        selected["recommendation"] = recommendation(catalog, selected, query)
        request_id = uuid4().hex
        if not insert_result(journal, request_id, query, selected):
            raise sqlite3.IntegrityError("Clarification ID already exists")
        journal.execute(
            "INSERT INTO search_choices VALUES (?, ?, 'role', ?)", (parent_id, request_id, option),
        )
        return 303, request_id


def extra_content(result, parent_id, *, addon_route="/select-offer",
                  return_route="/?result=", addon_heading=None, addon_price=None):
    question = result.get("clarification")
    if question and question.get("kind") == "upgrade":
        package = ""
        if question.get("package_options"):
            options = "".join(
                f'<option value="{key}"{" selected" if key == question.get("license_model") else ""}>{value}</option>'
                for key, value in LICENSE_MODELS.items())
            package = f"""<label>Модель лицензии (если известна)
<select name="license_model"><option value="">Любая</option>{options}</select></label>
<label>Количество пользователей (если известно)
<input type="number" min="1" max="999" name="seats" value="{escape(question.get("seats", ""))}"></label>"""
        heading = "С какой версии на какую хотите перейти?"
        source_label, source_hint = "Установленная версия или редакция", "2025 Basic"
        target_label, target_hint = "Нужная версия или редакция", "2026 Basic"
        if question.get("source_year_product"):
            heading = "Какая версия SchemaAgent у вас установлена и на какой продукт хотите перейти?"
            source_label, source_hint = "Год установленной версии", "2024"
            target_label, target_hint = "Целевой продукт", "SchemaAgent или MissionKit"
        return f"""<section><h2>{heading}</h2>
<form action="/clarify" method="post" class="field">
<input type="hidden" name="parent_id" value="{escape(parent_id)}">
<input type="hidden" name="token" value="{escape(question["token"])}">
<label>{source_label} <input required maxlength="80" name="source" placeholder="{source_hint}"></label>
<label>{target_label} <input required maxlength="80" name="destination" placeholder="{target_hint}"></label>
{package}<button>Показать поставки</button></form></section>"""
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
    previous = result.get("previous_result")
    back = (f'<p><a href="{escape(return_route + previous)}">Вернуться к предыдущему товару</a></p>'
            if previous else "")

    def inspect_offer(card, label=None):
        caption = f'Дополнения · {label}' if label else 'Посмотреть дополнения'
        if not parent_id or (not related.get("browse_nested") and (result.get("addon_path") or not card.get("task"))):
            return ""
        return (f'<form action="{escape(addon_route)}" method="post" class="addon-select">'
                f'<input type="hidden" name="parent_id" value="{escape(parent_id)}">'
                f'<input type="hidden" name="sku" value="{escape(card["id"])}">'
                f'<button type="submit">{escape(caption)}</button></form>')

    if related.get("status") == "options":
        base = next((c for c in result.get("results", []) if c["id"] == related["base_id"]), None)
        base_name = (base or {}).get("catalog_label") or related.get("base_name") or (product_label(base) if base else "")
        edition = re.fullmatch(r"Новософт Handy Backup \(лицензии\), стоимость 1 лицензии (?:для )?версии (Standard|Professional)", base_name)
        if edition:
            base_name = f"Handy Backup {edition[1]}"
        heading = addon_heading or (f"Дополнения — {base_name}" if base_name else "Дополнения к выбранному товару")
        items = []
        groups = {}
        group_sources = {}
        colors = {"черный": ("Чёрный", "#272b30"), "голубой": ("Голубой", "#159fc7"),
                  "пурпурный": ("Пурпурный", "#b63580"), "желтый": ("Жёлтый", "#e6bd20")}
        sources = {card.get("source") for card in related["choices"]}
        shared_source = next(iter(sources)) if len(sources) == 1 else None
        for card in related["choices"]:
            title = product_label(card)
            if card.get("kind") == "backup_module" and not card.get("catalog_label"):
                title = "Модуль " + title.rsplit("для Standard или Professional ", 1)[-1]
            source_link = ""
            if card.get("source") and not shared_source:
                source_link = f'<a href="{escape(card["source"])}">Описание у производителя</a>'
            group = card.get("variant_group")
            label = card.get("variant_label")
            if group == "hdmi":
                label = variant_label("hdmi", card["name"]) or label
            variant_title = card.get("variant_title")
            sku = escape(card["id"])
            price = addon_price(card) if addon_price else ""
            price_html = f'<p class="small">{escape(price)}</p>' if price else ""
            marker = ""
            description = card["reason"]
            if card.get("kind") == "g3410_ink":
                color = card.get("color") or card["name"].removeprefix("Картридж ").split()[0]
                choice = colors.get(color.casefold().replace("ё", "е"))
                if choice:
                    label, swatch = choice
                    marker = f'<i aria-hidden="true" style="background:{swatch}"></i>'
                    group = "g3410_ink"
                    variant_title = "Чернила Canon GI-490"
                    description = "Для дозаправки выберите цвет, который заканчивается в принтере."
            if group and label and variant_title:
                if group not in groups:
                    groups[group] = []
                    group_sources[group] = source_link
                    if group == "g3410_ink":
                        items.insert(0, group)
                    else:
                        items.append(group)
                    group_heading = card.get("task") or variant_title
                    group_label = f'<p>{escape(variant_title)}</p>' if group_heading != variant_title else ""
                    group_attr = ' data-switch-options' if group == 'switch' else ''
                    groups[group].append(f'<li data-addon-group="{escape(group)}"><h3>{escape(group_heading)}</h3>{group_label}'
                                         f'<p>{escape(description)}</p><div class="addon-variants"{group_attr}>')
                variant_name = f'{title} · {label}' if group == 'switch' else title
                groups[group].append(f'<div class="addon-variant" data-addon-sku="{sku}"><a href="{escape(card["url"])}" '
                                     f'data-product-label="{escape(variant_name)}" title="{escape(variant_name)}">'
                                     f'{marker}{escape(label)}</a>{price_html}{inspect_offer(card, label)}</div>')
                continue
            if card.get("task"):
                heading_html = (f'<h3>{escape(card["task"])}</h3>'
                                f'<a href="{escape(card["url"])}">{escape(title)}</a>')
            else:
                heading_html = f'<h3><a href="{escape(card["url"])}">{escape(title)}</a></h3>'
            facts = f'<p class="model-facts">{escape(card["facts"])}</p>' if card.get('facts') else ''
            model_picker = ""
            others = card.get("other_models")
            if others and parent_id:
                options = "".join(f'<option value="{escape(m["id"])}">{escape(product_label(m) + (" · " + m["facts"] if m.get("facts") else ""))}</option>' for m in others)
                model_picker = (f'<details class="other-models"><summary>Другие варианты для этой задачи ({len(others)})</summary>'
                                f'<form action="{escape(addon_route)}" method="post" class="addon-select model-select">'
                                f'<input type="hidden" name="parent_id" value="{escape(parent_id)}">'
                                f'<label>Модель <select name="sku">{options}</select></label>'
                                f'<button type="submit">Открыть выбранную модель и дополнения</button>'
                                f'</form></details>')
            items.append(f'<li data-addon-sku="{sku}">{heading_html}{facts}<p>{escape(card["reason"])}</p>'
                         f'{price_html}{source_link}{inspect_offer(card)}{model_picker}</li>')
        rendered = (
            ''.join(groups[item]) + '</div>' + group_sources[item] + '</li>' if item in groups else item
            for item in items
        )
        footer = (f'<a href="{escape(shared_source)}">Описание у производителя</a>'
                  if shared_source else "")
        return (f'{back}<section aria-labelledby="addons-title"><h2 id="addons-title">{escape(heading)}</h2>'
                f'<ul class="cards addon-cards">{"".join(rendered)}</ul>{footer}</section>'
                + (SWITCH_PICKER if "switch" in groups else ""))
    if related.get("status") != "shown":
        return back
    card = related["card"]
    base_name = next((product_label(c) for c in result.get("results", []) if c["id"] == related["base_id"]), "выбранный товар")
    return f"""{back}<section aria-labelledby="recommendation-title" data-addon-sku="{escape(card['id'])}">
<h2 id="recommendation-title">{escape(addon_heading or 'Дополнение — ' + base_name)}</h2>
<h3><a href="{escape(card["url"])}">{escape(product_label(card))}</a></h3>
<p class="sku">SKU {escape(card["id"])} · доступен по срезу каталога</p>
<p>{escape(related["reason"])}</p>
<p>{escape(related["condition"])}</p>{inspect_offer(card)}
<p><a href="{escape(related["source"])}">Матрица совместимости производителя</a></p>
</section>"""


class CHandler(SearchHandler):
    engine = staticmethod(search)
    load_result = staticmethod(active_result)

    def send_page(self, status, **values):
        result = values.get("result")
        if result is not None:
            related = result.get("recommendation") or {}
            with closing(sqlite3.connect(self.server.catalog_uri, uri=True)) as catalog:
                if related.get("status") in {"options", "shown"} and "browse_nested" not in related:
                    related["browse_nested"] = enabled(catalog)
                apply_catalog_labels(catalog, result)
            values["parent_id"] = self.result_id
            values["extra"] = extra_content(result, self.result_id)
        super().send_page(status, **values)

    def handle_selection(self, form, *, advisor=False):
        if form is None:
            return
        if set(form) != {"parent_id", "sku"} or any(len(v) != 1 for v in form.values()):
            return self.send_error(400)
        parent_id, sku = form["parent_id"][0], form["sku"][0]
        if not REQUEST_ID.fullmatch(parent_id) or not (sku.isascii() and sku.isdecimal() and len(sku) <= 32):
            return self.send_error(400)
        try:
            with closing(sqlite3.connect(self.server.journal)) as journal, closing(
                sqlite3.connect(self.server.catalog_uri, uri=True)
            ) as catalog:
                journal.execute("PRAGMA foreign_keys=ON")
                status, request_id = select_offer(journal, catalog, parent_id, sku, advisor=advisor)
        except sqlite3.Error:
            self.send_page(503, message="Выбор временно недоступен. Повторите попытку.")
            return
        if status != 303:
            return self.send_error(status)
        if advisor:
            self.send_response(303)
            self.send_header("Location", f"/assist?result={request_id}")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
        else:
            self.redirect_result(request_id)

    def do_POST(self):
        if self.path == "/select-offer":
            return self.handle_selection(self.read_form())
        if self.path != "/clarify":
            super().do_POST()
            return
        form = self.read_form()
        if form is None:
            return
        upgrade_fields = {"parent_id", "token", "source", "destination"}
        is_upgrade = upgrade_fields <= set(form) <= upgrade_fields | {"license_model", "seats"}
        if (set(form) != {"parent_id", "token", "choice"} and not is_upgrade) or any(len(v) != 1 for v in form.values()):
            self.send_error(400)
            return
        parent_id, token = form["parent_id"][0], form["token"][0]
        option = form["choice"][0] if "choice" in form else (form["source"][0].strip(), form["destination"][0].strip(),
                    form.get("license_model", [""])[0], form.get("seats", [""])[0].strip())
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
            if status == 400 and isinstance(option, tuple):
                message = "Проверьте обе версии или редакции. Если указали количество пользователей, введите целое число от 1 до 999."
            self.send_page(status, query=query, result=json.loads(raw_result), message=message)


if __name__ == "__main__":
    main(CHandler, (CHOICES_SCHEMA, SELECTION_SCHEMA, UPGRADE_SCHEMA), __doc__)

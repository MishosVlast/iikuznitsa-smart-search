"""Verified Windows desktop offers for three common authoring tasks."""
import re
from dataclasses import dataclass, replace

from night_addons import fetch
from night_policy import attributes, norm, result, segments, verified


@dataclass(frozen=True)
class Application:
    sku: str
    name: str
    note: str
    source: str


APPLICATIONS = {
    "archive": Application("149018", "WinRAR", "WinRAR собирает файлы и папки в RAR-архив и защищает содержимое паролем. Эта поставка для физлица.", "https://www.win-rar.com/encrypt-rar-file.html"),
    "drawing": Application("516375", "nanoCAD", "Основной модуль nanoCAD 26 позволяет начертить план, нанести размеры и сохранить чертёж в DWG. Предложение включает локальную лицензию на один год для юрлица.", "https://www.nanocad.ru/products/platforma/"),
    "video": Application("541428", "ВидеоМОНТАЖ", "В редакторе ВидеоМОНТАЖ можно обрезать и соединить клипы, вырезать фрагменты и наложить музыку. В карточке представлена редакция Делюкс на один год.", "https://video-editor.su/"),
}
ARCHIVE = re.compile(r"архив|заархив|запаков|упаков|упакова|упакуй|сжать|сжатие")
PASSWORD = re.compile(r"парол|запарол|шифр")
DRAWING = re.compile(r"черт[иеё]|черт[её]ж|начерт|планировк|\bплан\b|размер|проектир|сапр|нарисов")
VIDEO = re.compile(r"видео|ролик|клип|видеоряд|съемк")
EDIT = re.compile(r"монтаж|монтир|смонт|скле|склей|соедин|обрез|вырез|нарез|собрать|музык|саундтрек|звуков\w* дорожк")


def desktop_task(text):
    if (ARCHIVE.search(text) and PASSWORD.search(text)) or "winrar" in text:
        return "archive"
    if (DRAWING.search(text) and re.search(r"\b(?:dwg|двг)\b", text)) or "nanocad" in text:
        return "drawing"
    if VIDEO.search(text) and EDIT.search(text):
        return "video"
    return None


def task_offer(db, kind, text, reading):
    app = APPLICATIONS[kind]
    card = fetch(db, app.sku)
    filters = replace(reading, attrs=attributes(None, segments(text), 0, None))
    cards = []
    unsupported = re.search(r"mac\s?os|макос|макбук|линукс|linux|ubuntu|android|андроид|iphone|ios\b|айфон|бесплатн|в браузере|онлайн[- ]редактор", text)
    if kind == "archive":
        unsupported = unsupported or re.search(r"восстанов\w*.{0,25}парол|забы\w*.{0,25}парол|подобрать пароль|взлом|формат\w*\s+7z|юрлиц|для организаци|для компани", text)
    if kind == "drawing":
        unsupported = unsupported or re.search(r"сетев\w* лицензи|подписк\w* на обновлени|продлен|физлиц|для дома|для личного", text)
    if kind == "video":
        unsupported = unsupported or re.search(r"видеокарт|оборудовани|монтажн\w* (?:стол|станци)|монтаж видеонаблюдения", text)
    if card and not unsupported and app.name.casefold() in norm(card["name"]):
        row = dict(card, params={k:[v] for k,v in card["params"]}, description="Платформа: Windows")
        if verified(row, filters, "base"):
            cards.append(row)
    decision = result("pick" if cards else "empty", filters, cards)
    if cards:
        decision.update(capability_note=app.note + " Платформа — Windows. Цена сверена 28 ноября.", capability_source=app.source)
    else:
        decision["empty_reason"] = "Для описанной задачи и указанных условий в демонстрационном срезе предложение не подтверждено."
    return decision

"""Resolve full-size DP and HDMI by signal role, independently of mention order."""
import re
from night_addons import fetch
from night_policy import price_limits, price_within, result

DP = re.compile(r"\b(?:display[ -]?port|dp|дисплей[ -]?порт)\b")
HDMI = re.compile(r"\b(?:hdmi|хдми)\b")
PORT = r"(displayport|hdmi)"
SOURCE = r"(?:ноутбук\w*|компьютер\w*|видеокарт\w*|источник\w*|\bпк\b|системник\w*)"
SCREEN = r"(?:монитор\w*|экран\w*|телевизор\w*|проектор\w*)"
QUESTION = "Какой разъём на выходе ноутбука или видеокарты: DisplayPort или HDMI?"
URL = "https://store.softline.ru/gopower/00-00027493-450373/"


def mentions_pair(text):
    return DP.search(text) and HDMI.search(text)


def signal_source(text):
    text = HDMI.sub("hdmi", DP.sub("displayport", text))
    arrows = re.findall(PORT + r"\s*(?:→|->|=>|\bto\b|на|в)\s*" + PORT, text)
    arrows += [(src, dst) for dst, src in re.findall(PORT + r"\s*(?:←|<-)\s*" + PORT, text)]
    roles = {src for src, dst in arrows if src != dst}
    # Split endpoint descriptions so a port on one device cannot bind to the other.
    text = re.sub(r"\s+(?:подключить|соединить)\s+(?=" + SOURCE + "|" + SCREEN + ")", ", ", text)
    chunks = re.split(r"[,;.!?\n]|\s+(?:а|и|к|подключить к|подключается к)\s+", text)
    for chunk in chunks:
        ports = set(re.findall(PORT, chunk))
        if len(ports) != 1:
            continue
        port = ports.pop()
        output = re.search(r"\bвыход\w*|\boutput\b", chunk)
        input_ = re.search(r"\bвход\w*|\binput\b", chunk)
        if not output and not input_:
            output, input_ = re.search(SOURCE, chunk), re.search(SCREEN, chunk)
        if bool(output) != bool(input_):
            roles.add(port if output else ("hdmi" if port == "displayport" else "displayport"))
    return roles.pop() if len(roles) == 1 else None


def adapter_offer(db, text, reading, reply):
    source = signal_source(text)
    if reply:
        simple = reply.strip(" .!?").casefold()
        if DP.fullmatch(simple) or HDMI.fullmatch(simple):
            source = "displayport" if DP.fullmatch(simple) else "hdmi"
        elif signal_source(reply):
            source = signal_source(reply)
    if not source:
        decision = result("ask", reading)
        decision["question"] = QUESTION
        return decision
    if source == "hdmi":
        decision = result("empty", reading)
        decision["empty_reason"] = "Для выхода HDMI и входа DisplayPort нужен преобразователь HDMI → DisplayPort. В публичном срезе подходящая модель не подтверждена."
        return decision
    card = fetch(db, "450373")
    restricted = re.search(r"mini\s*[- ]?(?:dp|display)|мини[- ]?дисплей|usb[- ]?c|дву(?:направлен|сторон)|в обе стороны|для физлиц|для дома|hdmi\s*\(?(?:f\b|мама)|гнездо hdmi|8к|8k|144\s*(?:гц|hz)", text)
    if not card and not restricted:
        reference = db.execute("SELECT url FROM offers WHERE id=? AND available=0", ("450373",)).fetchone()
        if reference and reference[0] == URL:
            decision = result("empty", reading)
            decision.update(empty_reason="Доступной позиции для покупки в демонстрационном срезе нет.",
                            capability_note="Для выхода DisplayPort ноутбука и входа HDMI монитора подходит кабель-переходник GoPower 00-00027493, SKU 450373. Длина 1,8 м, на обоих концах штекеры. Сигнал идёт только от DisplayPort к HDMI. По проверке 28 ноября у Softline временно нет в наличии.",
                            capability_source=URL)
            return decision
    if (not card or card["url"] != URL or restricted
            or not all(price_within(card["price"], limit) for limit in price_limits(text) if limit)):
        decision = result("empty", reading)
        decision["empty_reason"] = "Переходник DisplayPort → HDMI со всеми указанными условиями в срезе не подтверждён."
        return decision
    decision = result("pick", reading, [card])
    decision.update(capability_note="Выход DisplayPort ноутбука → вход HDMI монитора. У кабеля GoPower длиной 1,8 м два штекера: он подключается напрямую и передаёт сигнал только в эту сторону. Поставка для юрлиц и ИП.", capability_source=URL)
    return decision

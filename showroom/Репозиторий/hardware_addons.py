"""Catalog evidence shared by recommendations for desktop equipment."""
import re


def ethernet_patch_cord(name):
    title = name.casefold()
    length = re.search(r'(?<![\d.])([1-5](?:[.,]\d+)?)\s*м\b', title)
    return bool(
        'патч-корд' in title and len(re.findall(r'rj-?45', title)) == 2 and length
        and 1 <= float(length[1].replace(',', '.')) <= 5
        and re.search(r'\b(?:cat\.?\s*|кат\.?\s*)[56][eе]?\b', title)
        and not re.search(r'упак\.?\s*:\s*[2-9]|упак\.?\s*:\s*\d{2,}', title)
    )


def wired_usb_headset(attrs):
    return (
        'Гарнитура' in attrs.get('Тип', ())
        and 'Проводное' in attrs.get('Подключение', ())
        and 'USB 2.0 Type-A' in attrs.get('Интерфейс подключения', ())
        and bool(attrs.get('Крепление микрофона', set()) - {'другое или отсутствует', 'не определено', 'Нет'})
    )

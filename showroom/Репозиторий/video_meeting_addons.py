"""Accessories for a participant joining desktop video meetings."""
import re

from hardware_addons import ethernet_patch_cord, wired_usb_headset
from office_addons import catalog_candidates


# Catalog families with confirmed computer video meetings. Keep add-ons, server
# deployments and physical meeting-room tariffs outside this participant profile.
MEETING_LICENSES = {
    '414326': r'мтс линк optimum 30\s*\(лицензия.*до 30 участников вебинара',
    '447242': r'мтс линк стандарт\s*\(лицензия\)',
    '447243': r'мтс линк про\s*\(лицензия\)',
    '337262': r'контур\.толк\s*\(лицензия бизнес(?: плюс)?\).*виртуальн\w+ комнат',
}

# The feed omits USB and mounting details for several webcams. Confirm
# participant cameras separately so a presentation camera cannot fill this slot.
WEBCAM_SOURCES = {
    'defender g-lens 2593': 'https://defender.ru/catalog/webcams/13833',
    'oklick ok-c008fh': 'https://static.oklick.ru/data/download/manuals/ok-c008fh_manual.pdf',
    'a4tech pk-920h': 'https://www.a4tech.com/product.aspx?cid=385&id=37&tid=21',
}

TASKS = {
    '89623': 'Подключиться с видео',
    '88831': 'Говорить без эха от колонок',
    '80081': 'Подключиться без Wi‑Fi',
    '84206': 'Освободить USB-порты для звонка',
}


def task_reason(category, name, attrs, description, webcam_source):
    if category == '89623':
        if webcam_source:
            return ('Если встроенной камеры нет или её неудобно направить, поставьте веб-камеру на уровне глаз. '
                    'Проверьте разъём и поддержку вашей ОС. Качество видео зависит и от связи.')
    elif category == '88831' and wired_usb_headset(attrs):
        return ('Если микрофон ловит звук из колонок, переключите звук встречи на гарнитуру. '
                'Вы будете слышать участников в наушниках, а говорить в микрофон гарнитуры. Нужен USB-A.')
    elif category == '80081' and ethernet_patch_cord(name):
        return ('Если на встрече пропадает звук из-за слабого Wi‑Fi, подключите компьютер к роутеру по кабелю. '
                'Проверьте длину кабеля и наличие портов RJ45 с обеих сторон.')
    elif category == '84206' and re.search(r'(?<!\d)[4-8]\s*×\s*USB\s*[23]', description, re.I):
        return ('Если свободных портов не хватает, перенесите мышь и клавиатуру на USB-концентратор. '
                'Так у камеры и гарнитуры останутся порты на компьютере. Сверьте разъём концентратора с ПК.')
    return None


def video_meeting_addons(db, base, excluded):
    license_name = MEETING_LICENSES.get(base.get('group_id'))
    webinar = base.get('group_id') == '414326'
    roles = {'Полная версия', 'Full', 'Подписка', None} if webinar else {'Полная версия', 'Full', 'Подписка'}
    if (not license_name or base.get('role') not in roles
            or not re.search(license_name, base['name'], re.I)
            or re.search(r'продлен|переход|обновлен|дозакуп|техподдержк', base['name'], re.I)):
        return []

    selected = {}
    for sku, name, url, category, attrs, description in catalog_candidates(db, list(TASKS), excluded):
        if category in selected:
            continue
        webcam_source = next((url for model, url in WEBCAM_SOURCES.items() if model in name.casefold()), None) if category == '89623' else None
        reason = task_reason(category, name, attrs, description, webcam_source)
        if reason:
            if webinar and category in {'89623', '88831'}:
                reason = 'Для ведущего или спикера. ' + reason
            selected[category] = dict(id=sku, name=name, url=url, task=TASKS[category],
                                      reason=reason, source=webcam_source, kind='video_meeting_task')
            if len(selected) == len(TASKS):
                break
    return [selected[key] for key in TASKS if key in selected]

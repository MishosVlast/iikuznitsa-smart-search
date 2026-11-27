"""Equipment for a desktop remote-access session, matched to catalog facts."""
import re

from hardware_addons import ethernet_patch_cord, wired_usb_headset
from office_addons import catalog_candidates


TASKS = {
    '82080': 'Доступ при кратком отключении света',
    '80081': 'Подключение без Wi-Fi',
    '88831': 'Разговор во время удалённой помощи',
    '80843': 'Удалённый экран и инструкции рядом',
}


def task_reason(category, name, attrs):
    def has(key, value):
        return value in attrs.get(key, ())

    if category == '82080':
        powers = attrs.get('Эффективная мощность', ())
        if has('Тип ИБП', 'Интерактивный (line-interactive)') and len(powers) == 1:
            watts = next(iter(powers))
            if watts.isdecimal() and int(watts) > 0:
                return (
                    'Если в офисе ненадолго пропадёт свет, ИБП поддержит питание удалённого ПК и роутера. '
                    f'Сверьте разъёмы и общую нагрузку: предел модели — {watts} Вт. '
                    'Для сеанса также нужна работающая сеть.'
                )
    elif category == '80081':
        if ethernet_patch_cord(name):
            return (
                'Если сеанс прерывается из-за слабого Wi-Fi, подключите удалённый ПК к роутеру кабелем. '
                'На обоих устройствах нужен порт RJ45.'
            )
    elif category == '88831':
        if wired_usb_headset(attrs):
            return (
                'Если нужно объяснять действия коллеге во время сеанса, подключите гарнитуру к своему ПК '
                'и говорите через привычное приложение для звонков. Нужен порт USB-A.'
            )
    elif category == '80843':
        if has('Разрешение экрана', 'FullHD') and has('Интерфейсы', 'HDMI'):
            return (
                'Оставьте удалённый рабочий стол на одном экране, а заявку или инструкцию откройте на втором. '
                'Проверьте, есть ли на вашем компьютере свободный видеовыход HDMI.'
            )
    return None


def remote_access_addons(db, base, category, raw, excluded):
    if (category not in {'327028', '327029', '327030'}
            or base.get('role') not in {'Полная версия', 'Full', 'Базовая', 'Подписка', 'ESD'}
            or re.search(
                r'продлен|обновлен|дополнительн|дозакуп|техподдержк|переход|миграци|сертификат|'
                r'управляющ\w+ сервер|конкурентн\w+ подключени|helpdesk|хелпдеск|'
                r'additional|custom namespace|remote workers|renewal|upgrade',
                base['name'], re.I,
            )):
        return []
    # In this category a license may be solely a mobile client or an accessory.
    # Require evidence of a desktop platform before suggesting office equipment.
    if not re.search(r'Windows|mac\s?OS|Linux', raw, re.I):
        columns = {row[1] for row in db.execute('PRAGMA table_info(offers)')}
        if 'description' not in columns:
            return []
        description, = db.execute('SELECT description FROM offers WHERE id=?', (base['id'],)).fetchone()
        platform = re.search(r'Платформа:\s*([^•]+)', description or '')
        if not platform or not re.search(r'Windows|Mac\s?OS|Linux', platform[1], re.I):
            return []

    selected = {}
    for sku, name, url, category, attrs, _ in catalog_candidates(db, list(TASKS), excluded):
        if category in selected:
            continue
        reason = task_reason(category, name, attrs)
        if reason:
            selected[category] = dict(id=sku, name=name, url=url, kind='remote_access_task',
                                      task=TASKS[category], reason=reason)
            if len(selected) == len(TASKS):
                break
    return [selected[key] for key in TASKS if key in selected]

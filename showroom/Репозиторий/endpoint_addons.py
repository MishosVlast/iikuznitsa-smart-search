"""Complement corporate endpoint protection with separate operational tasks."""
import re

from office_addons import catalog_candidates


ENDPOINT_LICENSES = {
    '437421': (r'maxpatrol endpoint protection platform.*конфигурация endpoint protection',
               {'Полная версия', 'Full', 'Продление'}),
    '3953': (r'kaspersky endpoint security для бизнеса стандартный, базовая лицензия',
             {'Полная версия', 'Full'}),
}
TASKS = {
    '1033': 'Восстановить рабочие файлы',
    '62564': 'Научить сотрудников распознавать фишинг',
    '3205': 'Сохранить журналы Windows для разбора инцидента',
    '2942': 'Назначить ответственного за инцидент',
}


def task_details(category, name, attrs, description, devices):
    if attrs.get('Тип лицензии') != {'Полная версия'}:
        return None
    title = name.casefold()
    if category == '1033' and re.search(r'кибер бэкап облачный .*лицензия для рабочей станции\s*$', title):
        return (
            'Кибер Бэкап Облачный для рабочей станции',
            'Если после инцидента рабочие файлы повреждены или удалены, восстановите их из отдельной копии. '
            'Выбирайте облачное хранение, если оно разрешено в вашей организации.',
            'https://docs.cyberprotect.ru/ru-RU/CyberBackupCloud/26.07/user/recovery-cheat-sheet.html',
        )
    if category == '1033' and ('handy backup (лицензии), стоимость 1 лицензии версии standard' in title
                               or 'uranium backup (лицензии версии base)' in title):
        if not re.search(r'Минимальная покупка: от 1(?: до 1)? шт\.', description):
            return None
        return (name, 'Если после инцидента рабочие файлы повреждены, восстановите их из отдельной копии. '
                      'Этот вариант предназначен для Windows.', None)
    if category == '62564' and 'automated security awareness platform (лицензия)' in title:
        band = re.search(r'Минимальная покупка: от (\d+) до (\d+) шт\.', description)
        if not band or attrs.get('Срок действия') != {'12 мес.'}:
            return None
        lower, upper = map(int, band.groups())
        if devices and not devices <= set(range(lower, upper + 1)):
            return None
        return (
            'Kaspersky Automated Security Awareness Platform',
            'Потренируйте сотрудников распознавать подозрительные письма, прежде чем им встретится реальная рассылка. '
            f'Годовая поставка рассчитана на группу {lower}–{upper} человек. '
            'Сверьте число участников обучения.',
            'https://support.kaspersky.ru/ASAP/1.0/ru-RU/231870.htm',
            lower,
        )
    edition = re.search(r'rsyslog \(лицензия windows agent\), (basic|professional|enterprise)\s*$', title)
    if category == '3205' and edition:
        return (
            f'RSyslog Windows Agent {edition[1].title()}',
            'Чтобы после тревоги проверить, что происходило на компьютере, отправляйте системные журналы Windows '
            'в центральный сборщик. Нужен действующий Syslog-сервер и лицензия на каждый ПК с агентом.',
            'https://www.rsyslog.com/windows-agent/edition-comparison/',
        )
    if category == '2942' and title.startswith('helpdeskeddy (лицензия онлайн версия)') and re.search(r'при оплате на (?:1 месяц|1 год)', title):
        return (
            'HelpDeskEddy, онлайн-лицензия',
            'Если предупреждение требует действий нескольких сотрудников, заведите заявку с ответственным и сроком. '
            + ('Оплата за сотрудника авансом на год.' if 'при оплате на 1 год' in title else 'Оплата за сотрудника помесячно.'),
            'https://support.helpdeskeddy.com/ru/knowledge_base/art/387/cat/53/',
        )
    return None


def endpoint_addons(db, base, category, device_values, excluded):
    profile = ENDPOINT_LICENSES.get(base.get('group_id'))
    if category != '650' or not profile:
        return None
    pattern, roles = profile
    if base.get('role') not in roles or not re.search(pattern, base['name'], re.I):
        return None

    devices = {int(value) for value in device_values if value.isdecimal()}
    selected = {}
    training_minimum = None
    for sku, name, url, category, attrs, description in catalog_candidates(db, list(TASKS), excluded):
        if category in selected and category != '62564':
            if category != '2942' or 'при оплате на 1 месяц' not in name or 'при оплате на 1 месяц' in selected[category]['name']:
                continue
        details = task_details(category, name, attrs, description, devices)
        if details is None:
            continue
        label, reason, source, *training_band = details
        if training_band:
            lower = training_band[0]
            if training_minimum is not None and lower >= training_minimum:
                continue
            training_minimum = lower
        selected[category] = dict(id=sku, name=name, display_name=label, url=url, task=TASKS[category],
                                  reason=reason, kind='endpoint_protection_task', source=source)
    return [selected[key] for key in TASKS if key in selected]

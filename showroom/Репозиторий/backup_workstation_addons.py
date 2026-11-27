"""Equipment for file backup and recovery on supported workstation licenses."""
import re

from office_addons import catalog_candidates, matches


# A backup-category label alone does not establish eligible workloads, local
# destinations, or USB recovery. Each supported license scope has vendor evidence.
PROFILES = {
    '442025': (
        r'Кибер Бэкап Облачный .*Лицензия для рабочей станции\s*$',
        'https://docs.cyberprotect.ru/ru-RU/CyberBackupCloud/26.07/user/selecting-destination.html',
        'https://docs.cyberprotect.ru/ru-RU/CyberBackupCloud/26.07/user/bootable-media-bm.html',
    ),
    '54520': (
        r'Uranium Backup \(лицензии версии Base\)',
        'https://www.uranium-backup.com/',
        'https://www.uranium-backup.com/support/manual/drive-image-system-state/how-to-execute-the-restore-from-a-drive-image-backup-with-the-uranium-backup-recovery-disk/',
    ),
}

TASKS = {
    '90092': 'Копия, которую можно отключить',
    '98190': 'Копирование в сетевую папку по расписанию',
    '82080': 'Питание во время копирования',
    '90395': 'Запуск восстановления после сбоя',
}


def task_reason(category, name, attrs, description):
    if category == '90092' and matches(category, name, attrs, description):
        return ('Сделайте отдельную копию важных файлов на USB-диске и отключите его после записи. '
                'Так копия останется доступна, даже если рабочий диск выйдет из строя или файлы зашифрует вредоносная программа. '
                'Сверьте объём файлов с ёмкостью диска.')
    if category == '98190' and {'SMB', 'SMB/CIFS'} & attrs.get('Сетевые сервирсы', set()):
        return ('Если копии должны создаваться по расписанию даже без подключённого USB-диска, '
                'сохраняйте их в сетевую папку SMB с учётной записью. '
                'Перед покупкой уточните, входят ли диски в комплект NAS.')
    if category == '82080' and 'Интерактивный (line-interactive)' in attrs.get('Тип ИБП', ()):
        powers = attrs.get('Эффективная мощность', ())
        if len(powers) == 1:
            watts = next(iter(powers))
            if watts.isdecimal() and int(watts) > 0:
                return ('Если свет погаснет во время копирования, ИБП даст время корректно завершить работу ПК. '
                        f'Сверьте разъёмы, время работы от батареи и общую нагрузку. Предел этой модели — {watts} Вт.')
    if (category == '90395' and attrs.get('Ёмкость') == {'32'}
            and {'USB 2.0', 'USB 3.0', 'USB 3.1', 'USB 3.2'} & attrs.get('Интерфейс', set())):
        return ('Если система перестанет загружаться, заранее подготовленная флешка запустит среду восстановления. '
                'Используйте пустой носитель, проверьте загрузку с USB и сохраните саму резервную копию отдельно.')
    return None


def backup_workstation_addons(db, base, category, excluded):
    profile = PROFILES.get(base.get('group_id'))
    if category not in {'1033', '434126'} or not profile or base.get('role') not in {'Полная версия', 'Full'}:
        return []
    license_name, destination_source, recovery_source = profile
    if not re.search(license_name, base['name'], re.I) or re.search(
            r'продлен|обновлен|дозакуп|техподдержк|переход|миграци|сертификат|renewal|upgrade', base['name'], re.I):
        return []

    sources = {'90092': destination_source, '98190': destination_source, '90395': recovery_source}
    selected = {}
    for sku, name, url, category, attrs, description in catalog_candidates(db, list(TASKS), excluded):
        if category in selected:
            continue
        reason = task_reason(category, name, attrs, description)
        if reason:
            selected[category] = dict(id=sku, name=name, url=url, kind='backup_workstation_task',
                                      task=TASKS[category], reason=reason, source=sources.get(category))
            if len(selected) == len(TASKS):
                break
    return [selected[key] for key in TASKS if key in selected]

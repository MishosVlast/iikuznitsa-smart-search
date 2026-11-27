"""Complement a new business endpoint-security license with distinct office safeguards."""
import re

from office_addons import catalog_candidates, matches


TASKS = {
    '62564': 'Обучение сотрудников',
    '90092': 'Отдельная копия документов',
    '82080': 'Сохранение работы при отключении света',
    '1033': 'Восстановить рабочие файлы после инцидента',
}


def antivirus_addons(db, excluded):
    selected = {}
    for sku, name, url, category, attrs, description in catalog_candidates(db, list(TASKS), excluded):
        if category in selected:
            continue
        source = None
        if category == '62564':
            # The endpoint seat count does not establish the number of trainees.
            # Offer the introductory cohort only, and show its purchase minimum.
            if ('security awareness' not in name.casefold()
                    or 'Полная версия' not in attrs.get('Тип лицензии', ())
                    or not {'12 мес.', '24 мес.'} & attrs.get('Срок действия', set())
                    or not re.search(r'Минимальная покупка: от 5 до 9 шт', description)):
                continue
            duration = 'Годовая' if '12 мес.' in attrs['Срок действия'] else 'Двухлетняя'
            reason = ('Научите коллег распознавать подозрительные письма до того, как они откроют вложение. '
                      f'{duration} лицензия рассчитана на учебную группу из 5–9 человек.')
            if 'kaspersky automated security awareness platform' in name.casefold():
                source = 'https://support.kaspersky.ru/ASAP/1.0/ru-RU/231870.htm'
        elif category == '90092':
            if not matches(category, name, attrs, description):
                continue
            reason = ('Сохраните копию рабочих файлов и отключите диск от компьютера. '
                      'Если файлы будут зашифрованы или удалены, у вас останется отдельная копия.')
        elif category == '82080':
            watts = sorted(attrs.get('Эффективная мощность', ()))
            if ('Интерактивный (line-interactive)' not in attrs.get('Тип ИБП', ())
                    or len(watts) != 1 or not watts[0].isdigit() or int(watts[0]) <= 0):
                continue
            reason = (f'При коротком отключении питания ИБП даст время сохранить документы и выключить ПК. '
                      f'Сверьте разъёмы и нагрузку рабочего места: предел этой модели — {watts[0]} Вт.')
        else:
            if (name.casefold() != 'новософт handy backup (лицензии), стоимость 1 лицензии версии standard'
                    or 'Полная версия' not in attrs.get('Тип лицензии', ())):
                continue
            reason = ('Если резервное копирование ещё не настроено, запланируйте копии файлов на совместимом ПК '
                      'и проверьте восстановление. Сверьте ОС, редакцию и место хранения.')
            source = 'https://www.handybackup.ru/backup-comparisons.shtml'
        selected[category] = dict(id=sku, name=name, url=url, kind='business_security_task',
                                  task=TASKS[category], reason=reason, source=source)
        if len(selected) == len(TASKS):
            break
    return [selected[key] for key in TASKS if key in selected]

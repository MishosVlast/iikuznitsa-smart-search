"""Catalog recommendations for a workstation that signs documents with GOST."""
import re

from office_addons import catalog_candidates, matches


TOKEN_SOURCE = 'https://kb.rutoken.ru/pages/viewpage.action?pageId=86049306'
TSP_SOURCE = 'https://cryptopro.ru/products/pki/tsp/client'


def signature_workstation(base):
    if base.get('role') not in {'Полная версия', 'Full', 'Обновление'}:
        return None
    name = base['name'].casefold()
    if 'на сервере' in name or 'серверная' in name:
        return None
    if base['group_id'] == '22268' and re.search(r'криптопро csp.*5\.0.*рабоче(?:е место|м(?: месте|\s*$))', name):
        return 'КриптоПро CSP 5.0'
    if (base.get('role') in {'Полная версия', 'Full'} and base['group_id'] == '345579'
            and re.search(r'криптоарм гост.*версии 3.*на одном рабочем месте', name)
            and 'защищенная почта' not in name):
        return 'КриптоАРМ ГОСТ 3'
    return None


def signature_addons(db, base, query, excluded):
    """Pick one distinct purchase per task, subject to the catalog snapshot."""
    windows_tasks = not re.search(
        r'\b(?:linux|линукс\w*|astra\s+linux|macos|mac\s+os|макос|android|андроид\w*|ios)\b|без\s+windows',
        query, re.I,
    )
    needs_token = windows_tasks and not re.search(
        r'\b(?:без\s+(?:ру)?токена|(?:ру)?токен\s+уже|(?:ру)?токен\s+не\s+нужен|уже\s+есть\s+(?:ру)?токен)\b', query, re.I,
    )
    tasks = ['687', '94641', '90092', '97732']
    selected = {}
    for sku, name, url, category, attrs, description in catalog_candidates(db, tasks, excluded):
        if category != '687' and category in selected:
            continue
        if category == '687':
            if not windows_tasks:
                continue
            if (needs_token and 'token' not in selected
                    and re.fullmatch(r'Актив Рутокен ЭЦП 3\.0 3120, версия 3120, сертификат ФСБ(?:, индивидуальная упаковка)?', name)
                    and description.startswith('Платформа: Windows')):
                task = 'Ключ подписи на токене'
                reason = ('Если нужен неизвлекаемый ключ, храните его на Рутокене. '
                          'Для этого варианта нужны Windows, USB и поддерживаемая сборка КриптоПро CSP 5.0 R3 '
                          'с режимом ФКН и защитой канала. Сертификат электронной подписи оформляется отдельно.')
                selected['token'] = dict(id=sku, name=name, display_name='Рутокен ЭЦП 3.0 3120',
                                         url=url, task=task, reason=reason, source=TOKEN_SOURCE, kind='signature_task')
            if (base['group_id'] == '22268' and 'tsp' not in selected
                    and re.search(r'КриптоПро TSP Client .*версии 5\.0 на одном рабочем', name)
                    and {'Полная версия'} == attrs.get('Тип лицензии')
                    and 'Юрлицо' in attrs.get('Пользователь', ())):
                selected['tsp'] = dict(
                    id=sku, name=name, display_name='КриптоПро TSP Client 5.0', url=url, kind='signature_task',
                    task='Метка времени для подписи',
                    reason=('Если регламент требует подтвердить время подписания, используйте клиент меток времени. '
                            'Понадобятся приложение с поддержкой TSP и доступ к службе меток времени. '
                            'Эта лицензия предназначена для организации с рабочим местом на Windows.'),
                    source=TSP_SOURCE,
                )
            continue
        if category == '94641':
            if not matches(category, name, attrs, description):
                continue
            task = 'Бумажный документ в электронном виде'
            reason = ('Если договор пришёл на бумаге, отсканируйте его, чтобы приложить читаемую копию к переписке '
                      'или использовать её в электронном документообороте. Сверьте драйвер сканера с вашей ОС.')
        elif category == '90092':
            if not matches(category, name, attrs, description):
                continue
            task = 'Резервная копия подписанных файлов'
            reason = ('Если рабочий компьютер выйдет из строя, отдельная копия поможет вернуть договоры. '
                      'Храните вместе сам документ и файл подписи, если подпись отсоединённая.')
        else:
            if not name.casefold().startswith('шредер ') or not re.search(r'\b[PР]-4\b', description, re.I):
                continue
            task = 'Утилизация лишних бумажных копий'
            reason = ('После перевода документов в электронный вид шредер пригодится для ненужных черновиков '
                      'с персональными данными. Сохраните бумажные оригиналы, которые ещё могут понадобиться.')
        selected[category] = dict(id=sku, name=name, url=url, kind='signature_task', task=task, reason=reason)
    if base['group_id'] == '22268':
        from workflow_addons import CRYPTOARM, NAS, select_workflow
        application = ('cryptoarm', 'Подписать файл и проверить подпись',
                       'Если в вашей системе документооборота нет приложения для работы с файлами подписи, '
                       'сверьте требования КриптоАРМ ГОСТ 3 к ОС и установленной версии CSP.', CRYPTOARM)
        for card in select_workflow(db, [application, NAS], excluded):
            selected[card['id']] = card
        priorities = ['token', 'tsp', *[key for key in selected if key not in {'token','tsp','94641','90092','97732'}],
                      '90092', '94641']
    else:
        priorities = ['token', 'tsp', '94641', '90092', '97732']
    return [selected[key] for key in priorities if key in selected][:4]

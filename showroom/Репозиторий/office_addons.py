"""Optional purchases for a desktop office suite, selected from the active feed."""
import json
import re

from search_b import store_url


TASKS = {
    "650": ("Защита рабочих компьютеров", "Для небольшой компании без действующей защиты. Сверьте число устройств и поддерживаемые ОС с условиями лицензии."),
    "90092": ("Копия документов на отдельном диске", "Скопируйте важные документы на внешний диск и отключите его: если компьютер выйдет из строя, у вас останется копия файлов."),
    "94641": ("Оцифровка бумажных документов", "Отсканируйте подписанный договор или справку, чтобы отправить электронную копию и сохранить оригинал."),
    "82833": ("Переключение слайдов", "Во время выступления переключайте слайды с пульта, не возвращаясь к компьютеру. Для приёмника нужен свободный USB-порт."),
    "93995": ("Печать документов", "Распечатайте заявление или договор, когда нужен экземпляр для подписи. Перед покупкой проверьте место для принтера и драйвер для вашей ОС."),
}


HOME_SUBSCRIPTION_TASKS = {
    "93995": ("Распечатать документы дома",
              "Когда школе или ведомству нужен бумажный экземпляр, распечатайте заявление или учебные материалы на листе A4. "
              "Проверьте драйвер принтера для вашей ОС."),
    "90092": ("Сохранить отдельную копию семейных файлов",
              "Скачайте важные документы и фото, если они хранятся только в облаке. "
              "Скопируйте их на внешний диск и отключите его после записи, чтобы иметь копию без доступа в интернет."),
    "94641": ("Оцифровать бумажные справки",
              "Если дома нет сканера, отсканируйте подписанное заявление или справку и отправьте копию, сохранив оригинал. "
              "Сверьте драйвер сканера с вашей ОС."),
    "127": ("Редактировать текст отсканированных документов",
            "Если документ есть только в виде скана, распознайте текст для работы в Word. Сверьте системные требования и срок отдельной лицензии."),
}


def desktop_suite(name, role, vendor):
    if role not in {None, 'Full', 'ESD', 'Полная версия', 'Подписка', 'Базовая'}:
        return False
    text = name.casefold().strip()
    if vendor:
        text = text.removeprefix(vendor.casefold() + ' ')
    # Match a suite and its end-user audience together; adjacent management,
    # security, migration and training products are separate catalog entries.
    suite = re.match(r'(?:microsoft )?(?:office(?:suite)?|mobioffice|365)\b', text)
    audience = re.search(r'\b(?:дом[а]?|семьи|бизнеса|персональн\w*|семейн\w*|family|personal|home|business)\b', text)
    service = re.search(r'продлен|обновлен|поддержк|миграци|обучени|переход|надстройк|плагин|add-in|security|backup', text)
    return bool(suite and audience and not service)


def matches(category, name, attrs, description, *, home_subscription=False):
    def has(key, value):
        return value in attrs.get(key, ())

    text = name.casefold()
    if category == '127':
        return 'finereader 15 standard (лицензия standalone на 1 год)' in text and has('Тип лицензии', 'Полная версия')
    if category == '650':
        return ('новая лицензия' in text and has('Тип лицензии', 'Полная версия')
                and has('Тип организации', 'Коммерческая') and has('Срок действия', '12 мес.')
                and re.search(r'на [1-5] (?:пк|устройств|пользовател)', text))
    if category == '90092':
        return has('Тип', 'HDD') and has('Форм-фактор', '2.5in') and any(
            value.startswith('USB') for value in attrs.get('Интерфейс', ()))
    if category == '94641':
        return has('Тип устройства', 'Сканер') and text.startswith('сканер ') and 'широкоформат' not in text
    if category == '82833':
        if home_subscription:
            return (has('Тип устройства', 'Клавиатура')
                    and has('Особенности', 'Встроенный цифровой блок')
                    and any(value.startswith('USB') for value in attrs.get('Интерфейс', ())))
        return has('Тип устройства', 'Презентер') and any(
            value.startswith('USB') for value in attrs.get('Интерфейс', ()))
    return has('Тип устройства', 'Принтер') and has('Тип принтера', 'Лазерный') and re.search(r'\b[aа]4\b', text + ' ' + description.casefold())


def catalog_candidates(db, tasks, excluded):
    """Available offers in price order, or the published demo's preset order."""
    columns = {row[1] for row in db.execute("PRAGMA table_info(offers)")}
    if 'description' not in columns:
        return
    if {'price', 'currency'} <= columns:
        eligible = "currency IN ('RUR', 'RUB') AND CAST(price AS REAL)>0"
        ordering = 'CAST(price AS REAL)'
    elif 'demo_rank' in columns:
        eligible, ordering = 'demo_rank IS NOT NULL', 'demo_rank'
    else:
        return
    placeholders = ','.join('?' for _ in tasks)
    rows = db.execute(
        f'SELECT id, name, url, category_id, params, description FROM offers WHERE available=1 '
        f'AND category_id IN ({placeholders}) AND {eligible} ORDER BY {ordering}, id', tasks)
    for sku, name, url, category, raw, description in rows:
        if sku in excluded or not name or not store_url(url):
            continue
        attrs = {}
        for key, value in json.loads(raw or '[]'):
            attrs.setdefault(key, set()).add(value)
        yield sku, name, url, category, attrs, description or ''


def office_addons(db, base, excluded):
    business = re.search(r'бизнес|business', base['name'], re.I)
    home_subscription = not business and (
        base.get('role') == 'Подписка' or re.search(r'подписк|subscription', base['name'], re.I)
    )
    tasks = ['650', '90092', '94641', '82833', '93995'] if business else ['93995', '90092', '94641', '127' if home_subscription else '82833']
    copy = HOME_SUBSCRIPTION_TASKS if home_subscription else TASKS
    selected = {}
    for sku, name, url, category, attrs, description in catalog_candidates(db, tasks, excluded):
        if category in selected:
            continue
        if not matches(category, name, attrs, description, home_subscription=home_subscription):
            continue
        task, reason = copy[category]
        selected[category] = dict(id=sku, name=name, url=url, kind='office_task',
                                  task=task, reason=reason)
        if len(selected) == len(tasks):
            break
    return [selected[category] for category in tasks if category in selected][:4]

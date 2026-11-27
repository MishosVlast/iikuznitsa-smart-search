"""Conditional add-on choices grounded in the current offer snapshot."""
import json
import re

from antivirus_addons import antivirus_addons
from backup_workstation_addons import backup_workstation_addons
from endpoint_addons import endpoint_addons
from office_addons import desktop_suite, office_addons
from remote_access_addons import remote_access_addons
from video_meeting_addons import video_meeting_addons
from workflow_addons import first_level_workflow
from second_level_addons import second_level_addons
from vulnerability_scanner_addons import vulnerability_scanner_addons
from catalog_terms import name_head, normalize
from search_b import EXACT_COUNT, VERSION, count_value, duration_months, store_url

def values(raw, key):
    return {v for k,v in json.loads(raw or '[]')
            if k == key and v and v.casefold() not in {'другое или отсутствует','не определено'}}


def audience(name):
    text = normalize(name)
    if "некоммерческ" in text:
        return "noncommercial"
    if "коммерческ" in text or "business" in text:
        return "commercial"
    if "академическ" in text or "academic" in text:
        return "academic"
    return None


COURSE = re.compile(r"электронный курс\s+([^,:;(]+)[,:]\s*(.+)", re.I)


def lesson(name):
    match = COURSE.search(name or "")
    if not match:
        return None
    subject, title = match.groups()
    topic = re.split(r",|\(лицензи", title, maxsplit=1, flags=re.I)[0].strip()
    if not topic or re.match(r"базовая версия|лицензия|сдо стандарт",topic,re.I):
        return None
    return normalize(subject).strip(), normalize(topic)


SCHOOL_SUBJECTS = {
    "математик": "математика", "физик": "физика", "биолог": "биология",
    "географ": "география", "истори": "история", "русск": "русский язык",
    "английск": "английский язык", "обществознани": "обществознание",
    "литератур": "литература", "окружающ": "окружающий мир", "хими": "химия",
}


def school_material(name):
    text = normalize(name or "")
    if re.search(r"\d\s*[-–—,]\s*\d+\s*класс", text):
        return None
    grades = re.findall(r"\b(1[01]|[1-9])\s+класс\b", text)
    subjects = {subject for stem, subject in SCHOOL_SUBJECTS.items()
                if re.search(r"\b" + stem, text)}
    if len(grades) != 1 or len(subjects) != 1:
        return None
    formats = [kind for phrase, kind in (
        ("тесты", "тесты"), ("лабораторные работы", "лабораторные работы"),
        ("интерактивные карты", "интерактивные карты"), ("наглядн", "наглядные материалы"),
    ) if phrase in text]
    if not formats:
        return None
    return grades[0], subjects.pop(), "сетевая версия" in text, formats[0]


def ink_series(name, vendor):
    # Keep the complete manufacturer, series and volume. Only a final
    # catalog part number may follow the comma.
    match = re.fullmatch(r"картридж (черный|голубой|пурпурный|желтый) ([^,]+),\s*[a-z0-9-]+",
                         normalize(name))
    if not match or not vendor:
        return None
    color, series = match.groups()
    prefix = normalize(vendor).strip() + " "
    if not series.startswith(prefix) or not re.search(r"\d", series[len(prefix):].split()[0]):
        return None
    return color, series


def applicable_support(base_name, support_name):
    base, support = normalize(base_name), normalize(support_name)
    if re.search(r"продлени\w*\s+(?:услуг\s+)?(?:техподдержк|технической поддержки)|начиная со? (?:\d|второго|третьего|четвертого)", support):
        return False
    if (re.search(r"сертификат на установку|услуг[аи] по установке", support)
            or set(VERSION.findall(support)) - set(VERSION.findall(base))):
        return False
    if "для бессрочн" in support and not re.search(r"бессрочн|постоянн|perpetual", base):
        return False
    if re.search(r"включает\s+\d+\s+(?:год\w*|месяц\w*)\s*$", base):
        return False
    terms, periods = duration_months(base), duration_months(support)
    if len(terms) == len(periods) == 1 and min(periods) > max(terms) and "бессрочн" not in base:
        return False
    # Named editions and installation types in the support SKU must be
    # backed by the base title, even when structured edition fields are blank.
    for pattern in (r"\b(?:viewer|creator)\b", r"\b(?:сетевое|локальное) рабочее место\b",
                    r"\bна одном (?:сервере|рабочем месте)\b", r"\b(?:кс[123]|tls-сервер\w*)\b"):
        if set(re.findall(pattern, support)) - set(re.findall(pattern, base)):
            return False
    required = {count_value(m) for m in EXACT_COUNT.finditer(support)}
    covered = {count_value(m) for m in EXACT_COUNT.finditer(base)}
    return required <= covered


G3410_INK_SOURCE = 'https://www.canon.cz/media/PIXMA%20G3410_PR_Spec%20Sheet_EM_Final_tcm126-1645305.pdf'
def print_accessories(db, excluded):
    options = (
        ('80081', 'Buro USB2.0-AM/BM-1.8M-MG', 'USB-кабель Buro A–B, 1,8 м',
         'Чтобы печатать без Wi-Fi, подключите принтер к компьютеру с портом USB-A. На стороне принтера нужен штекер USB-B.',
         'https://ij.manual.canon/ij/webmanual/Manual/All/G3010%20series/EN/NTR/ntr_t_05_04.html'),
        ('97682', 'Резак Fellowes Fusion A4', 'Резак для бумаги Fellowes Fusion A4',
         'Распечатайте несколько приглашений на одном листе A4 и разрежьте их по меткам, чтобы получить ровные края.', None),
        ('97635', 'Ламинатор Fellowes Spectra A4', 'Ламинатор Fellowes Spectra A4',
         'Чтобы памятка на стойке дольше выдерживала ежедневное использование, заламинируйте распечатку. Понадобится пакет для ламинирования подходящего формата.', None),
    )
    cards = []
    for category, name, title, reason, source in options:
        rows = db.execute('SELECT id, url, params FROM offers WHERE category_id=? AND name=? '
                          'AND available=1 ORDER BY id', (category, name))
        for sku, url, raw in rows:
            if sku in excluded or not store_url(url):
                continue
            if category == '80081' and (values(raw, 'Входной разъем') != {'Type-A'}
                                        or values(raw, 'Выходной разъем') != {'Type-B'}):
                continue
            cards.append(dict(id=sku, name=name, display_name=title, url=url, reason=reason,
                              kind='print_accessory', source=source))
            break
    return cards


G3410_INKS = {
    'Черный': ('Чёрные чернила', 'Печатаете много договоров или учебных материалов? Запас чёрных чернил пригодится, когда пора пополнить чёрный резервуар.'),
    'Голубой': ('Голубые чернила', 'Голубой цвет участвует в печати неба и морских оттенков на фотографиях. Пополните его запас, когда уровень в голубом резервуаре снизится.'),
    'Пурпурный': ('Пурпурные чернила', 'Для розовых и фиолетовых оттенков принтер использует пурпурные чернила. Этот флакон пригодится для дозаправки соответствующего резервуара.'),
    'Желтый': ('Жёлтые чернила', 'Жёлтые чернила нужны и для смешанных оттенков, например зелёного на цветных схемах. Флаконом можно пополнить жёлтый резервуар отдельно.'),
}


# Additional licenses listed separately by the vendor for these editions.
BACKUP_MODULES = {
    'OneDrive for Business': ('Standard', 'Если кто-то случайно удалит документ из общей папки OneDrive, вы сможете вернуть его из резервной копии.'),
    'Disk Image': ('Standard', 'Создайте образ всего диска, чтобы после сбоя восстановить компьютер целиком.'),
    'MS SQL': ('both', 'Перед массовой правкой записей сделайте копию базы SQL Server. Если в записи попадёт ошибка, вы сможете восстановить базу в том виде, в каком она была до правки.'),
    'MySQL': ('both', 'Перед обновлением сайта сохраните копию базы MySQL. Если обновление повредит данные, вы сможете восстановить их из этой копии.'),
    'MS Exchange': ('both', 'Сохраняйте резервные копии почты Exchange, чтобы после сбоя сервера восстановить переписку с клиентами.'),
    'Oracle': ('both', 'Если база Oracle повреждена, восстановите данные приложения из заранее созданной резервной копии.'),
    '1C': ('both', 'Сделайте копию базы 1С перед обновлением. Если обновление прервётся, вы сможете восстановить базу со всеми документами и проводками, которые были в ней на момент копирования.'),
}


def backup_modules(db, base, vendor, edition, excluded):
    prefix = f'{vendor} Handy Backup (Плагины), для Standard или Professional '
    rows = db.execute(
        'SELECT id, name, url, params FROM offers WHERE available=1 AND group_id=? '
        'AND vendor=? AND name LIKE ? ORDER BY id', (base['group_id'], vendor, prefix + '%'))
    options = {}
    for sku, name, url, params in rows:
        module = name.removeprefix(prefix)
        if module not in BACKUP_MODULES or module in options or sku in excluded:
            continue
        scope, reason = BACKUP_MODULES[module]
        if scope not in ('both', edition) or not store_url(url) or 'Add-on' not in values(params, 'Тип лицензии'):
            continue
        options[module] = dict(id=sku, name=name, url=url, kind='backup_module', reason=reason,
                               source='https://www.handybackup.ru/licenzirovanie.shtml')
    return list(options.values())


def workstation_lifecycle(base, vendor, name):
    if base.get('role') not in {'Продление', 'Миграция', 'Перекрестное обновление'}:
        return False
    if (base.get('group_id') == '3761' and vendor == '«Лаборатория Касперского»'
            and name.startswith('kaspersky small office security продлен')
            and re.search(r'\bпк\b', name)):
        return True
    if re.search(r'сервер|server|мобильн|mobile|android|ios|почт|mail|хранилищ|storage', name):
        return False
    if vendor == 'PRO32':
        return 'endpoint security' in name
    return vendor == 'Доктор Веб' and 'центр управлен' in name and bool(re.search(r'\bпк\b', name))


def choices(db, base, excluded):
    # Look up the actual base, also when called after a clarification.
    if not {"category_id","vendor","params"} <= {row[1] for row in db.execute("PRAGMA table_info(offers)")}:
        return []
    row = db.execute("SELECT category_id, vendor, params FROM offers WHERE id=? AND available=1",
                     (base['id'],)).fetchone()
    if not row:
        return []
    category, vendor, raw = row
    if workflow_cards := first_level_workflow(db, base, category, excluded):
        return workflow_cards
    if meeting_cards := video_meeting_addons(db, base, excluded):
        return meeting_cards
    if scanner_cards := vulnerability_scanner_addons(db, base, excluded):
        return scanner_cards
    if backup_cards := backup_workstation_addons(db, base, category, excluded):
        return backup_cards
    if remote_cards := remote_access_addons(db, base, category, raw or '', excluded):
        return remote_cards
    if desktop_suite(base['name'], base.get('role'), vendor):
        return office_addons(db, base, excluded)
    if category == '650':
        endpoint_cards = endpoint_addons(db, base, category, values(raw, 'К-во узлов'), excluded)
        if endpoint_cards is not None:
            return endpoint_cards
    if category == '650' and 'Юрлицо' in values(raw, 'Пользователь'):
        name = normalize(base['name'])
        role = base.get('role')
        new_endpoint = (role in {'Полная версия', 'Full', 'Базовая', 'Подписка', 'ESD'}
                        and not re.search(r'продлен|поддержк|переход|миграци|cross.grade', name))
        if (new_endpoint or workstation_lifecycle(base, vendor, name)) and (cards := antivirus_addons(db, excluded)):
            return cards
    backup = re.fullmatch(r'Новософт Handy Backup \(лицензии\), стоимость 1 лицензии (?:для )?версии (Standard|Professional)', base['name'])
    if backup and vendor == 'Новософт' and 'Полная версия' in values(raw, 'Тип лицензии'):
        modules = backup_modules(db, base, vendor, backup[1], excluded)
        if modules:
            return modules
    if secondary_cards := second_level_addons(db, base, category, raw or '', excluded):
        return secondary_cards
    args = ()
    if category == '82833' and re.match(r'мышь\b', normalize(base['name'])):
        query = "category_id IN ('82833','84502')"
        kind = 'mouse'
    elif (category == '870' and 'small business' in base['name'].casefold()
          and 'Коммерческая' in values(raw, 'Тип организации')
          and 'Подписка' in values(raw, 'Тип лицензии')):
        query = "category_id='650' AND name LIKE 'Kaspersky Small Office Security новая лицензия на 5 %'"
        kind = 'office_security'
    elif vendor and category == '62564' and (school := school_material(base['name'])):
        query = "vendor=? AND category_id=?"
        args = (vendor, category)
        kind = 'school'
    elif vendor and lesson(base['name']):
        query = "vendor=? AND category_id=? AND name LIKE ?"
        args = (vendor,category,'%лектронный курс%')
        kind = 'lesson'
    elif category == '94694' and (ink := ink_series(base['name'], vendor)):
        query = "category_id=? AND vendor=?"
        args = (category, vendor)
        kind = 'ink'
    elif (category == '93995' and vendor == 'Canon' and base['name'].casefold() == 'canon pixma g3410'
          and 'Canon G3410' in values(raw, 'Модель принтера')):
        query = "category_id='94694' AND vendor='Canon' AND name LIKE '%Canon GI-490,%'"
        kind = 'g3410_ink'
    elif category == '93995' and values(raw,'Модель принтера'):
        query = "category_id='94694'"
        kind = 'printer'
    elif base['role'] in ('Полная версия','Full') and base['group_id'] and vendor:
        if re.search(r"дополнительн\w* (?:модул|рабоч)|расширение лицензии",normalize(base['name'])):
            return []
        query = "group_id=? AND vendor=?"
        args = (base['group_id'],vendor)
        kind = 'support'
    else:
        return []

    cards = print_accessories(db, excluded) if kind == 'g3410_ink' else []
    names = set()
    topics = set()
    for sku,name,url,params in db.execute(
        'SELECT id,name,url,params FROM offers WHERE available=1 AND '+query+' ORDER BY id',args
    ):
        if sku in excluded or not name or normalize(name) in names or not store_url(url):
            continue
        edge_kind = kind
        if kind == 'mouse':
            if not re.search(r'(?:игровой коврик|коврик для (?:компьютерной )?мыши)',normalize(name)):
                continue
            reason = 'Коврик для работы с мышью. Выберите подходящий размер рабочей поверхности.'
        elif kind == 'office_security':
            if ('Полная версия' not in values(params, 'Тип лицензии')
                    or 'Коммерческая' not in values(params, 'Тип организации')
                    or '12 мес.' not in values(params, 'Срок действия')):
                continue
            return [dict(id=sku, name=name, url=url, kind=kind,
                         reason='Если небольшая компания оснащает рабочие места и защиты ещё нет, '
                                'можно добавить антивирус. Этот вариант рассчитан на 5 пользователей '
                                'на год. Перед покупкой сверьте ОС и число устройств.',
                         source='https://www.kaspersky.ru/small-business-security/small-office-security')]
        elif kind == 'school':
            other = school_material(name)
            if not other or other[:3] != school[:3] or other[3] == school[3] or other[3] in topics:
                continue
            topics.add(other[3])
            reason = f'Тот же предмет ({school[1]}) и класс ({school[0]}). Другой формат занятий — {other[3]}.'
        elif kind == 'lesson':
            other = lesson(name)
            subject, topic = lesson(base['name'])
            if not other or other[0] != subject or other[1] == topic or other[1] in topics:
                continue
            if ('сдо стандарт' in normalize(name)) != ('сдо стандарт' in normalize(base['name'])):
                continue
            topics.add(other[1])
            reason = f'Другая тема по той же специальности «{subject}». Выберите её, если этот раздел нужен в программе обучения.'
        elif kind == 'ink':
            other = ink_series(name, vendor)
            if not other or other[1] != ink[1] or other[0] == ink[0] or other[0] in topics:
                continue
            topics.add(other[0])
            reason = f'Если нужен другой цвет: {other[0]}. В каталоге указана та же серия — {ink[1]}.'
        elif kind == 'g3410_ink':
            colors = values(params, 'Цвет')
            if len(colors) != 1 or not colors <= G3410_INKS.keys():
                continue
            color = next(iter(colors))
            if color in topics or not name.casefold().startswith(f'картридж {color.casefold()} canon gi-490,'):
                continue
            title, reason = G3410_INKS[color]
            topics.add(color)
            cards.append(dict(id=sku, name=name, color=color, display_name=f'{title} Canon GI-490', url=url,
                              reason=reason, kind=kind, source=G3410_INK_SOURCE))
            continue
        elif kind == 'printer':
            common = {m for m in values(raw,'Модель принтера') & values(params,'Модель принтера')
                      if any(c.isdigit() for c in m)}
            if not common:
                continue
            reason = 'В обеих карточках указана модель принтера ' + ', '.join(sorted(common)) + '.'
        else:
            if name_head(name).strip() != name_head(base['name']).strip():
                continue
            support = values(params,'Тип лицензии') == {'Техподдержка'}
            extension = re.search(r"дополнительн\w* (?:модул\w*|рабоч\w* мест\w*)", normalize(name))
            if extension and not support:
                # Other modules can target a different edition or installation.
                # An explicit first seat and an additional seat form a grounded pair.
                if not re.search(r"первое рабочее место", normalize(base['name'])):
                    continue
                if not re.search(r"дополнительн\w* рабоч\w* мест", normalize(name)):
                    continue
            if not (support or extension):
                continue
            if support and (re.search(r"поддержк|support", normalize(base['name']))
                            or not applicable_support(base['name'], name)):
                continue
            editions = r"\b(?:enterprise|professional|standard|premium|ultimate|pro|базов\w*|профессиональн\w*|серверн\w*)\b"
            required = set(re.findall(editions, normalize(name)))
            if required - set(re.findall(editions, normalize(base['name']))):
                continue
            if audience(name) and audience(name) != audience(base['name']):
                continue
            if any(values(params,k) and values(raw,k) and values(params,k).isdisjoint(values(raw,k))
                   for k in ('Тип организации','Пользователь','Версия','Назначение','Модель лицензирования','Совместимая архитектура/платформа')):
                continue
            reason = 'Вариант техподдержки того же продукта и вендора. Уточните редакцию, срок, число мест и входит ли поддержка в лицензию.'
            if extension and not support:
                edge_kind = "extension"
                reason = 'Дополнительное рабочее место для той же программы. Сверьте редакцию и модель лицензирования.'
        cards.append(dict(id=sku,name=name,url=url,reason=reason,kind=edge_kind))
        names.add(normalize(name))
        if len(cards)==4:
            break
    return cards

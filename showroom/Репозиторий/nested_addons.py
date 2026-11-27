"""Browse complementary tasks and models from a prepared, verified catalog slice."""
from collections import defaultdict

AA_KEYBOARD_SOURCE = "https://support.logi.com/hc/fr-be/articles/360023464113-Wireless-Touch-Keyboard-K400-Plus-Technical-Specifications"

# The text describes the buyer's next task and the conditions to check.
TASKS = {
    'toner': ('Заменить закончившийся тонер', 'В описании картриджа указана выбранная модель принтера. Сверьте артикул, ресурс и производителя расходника перед заказом.'),
    'drum': ('Заменить фотобарабан по ресурсу', 'Когда принтер сообщает о выработке фотобарабана, нужен соответствующий блок изображения. Сверьте артикул и показания счётчика.'),
    'ink': ('Заправить нужный цвет', 'Выберите цвет, который заканчивается. Для этой модели Canon используется серия GI-490.'),
    'layout': ('Подготовить свой макет к печати', 'Если вы регулярно выпускаете памятки и таблички со своей графикой, редактор поможет разместить текст и рисунки в размер листа. Сверьте требования к ОС и условия лицензии.'),
    'battery': ('Держать запасную батарейку AA', 'Когда беспроводное устройство разрядится во время работы, замените элемент. Проверьте маркировку AA (LR6) и полярность.'),
    'aa_keyboard': ('Управлять компьютером у экрана', 'Если нужна беспроводная клавиатура с тачпадом для компьютера у экрана, Logitech K400 Plus использует две батарейки AA. Проверьте поддержку ОС и свободный порт USB для приёмника.'),
    'internal_disk': ('Установить диск в отсек NAS', 'Для WD Red Plus 4 ТБ сверьте артикул WD40EFPX с таблицей совместимости именно вашей модели и ревизии.'),
    'film': ('Защитить лист плёнкой', 'Подберите пакет по формату документа и допустимой толщине плёнки в паспорте ламинатора.'),
    'binder': ('Собрать страницы в брошюру', 'Когда комплект состоит из нескольких листов, скрепите их пружиной. Сверьте формат, объём блока и возможности переплётчика.'),
    'comb': ('Скрепить листы пружиной', 'Для переплёта подберите пластиковую пружину по толщине готового блока, шагу перфорации и пределу модели.'),
    'cover': ('Защитить первую и последнюю страницы', 'Добавьте обложки к комплекту перед переплётом. Проверьте формат листов и допустимую толщину для перфорации.'),
    'keyboard': ('Набирать текст на отдельной клавиатуре', 'Если ноутбук стоит на подставке или экран удалён от рабочего места, подключите отдельную клавиатуру. Сверьте интерфейс, раскладку и размер.'),
    'mouse': ('Управлять курсором на рабочем столе', 'Если тачпадом неудобно пользоваться рядом с внешней клавиатурой, добавьте мышь. Проверьте тип подключения и свободный порт.'),
    'pad': ('Подготовить поверхность для мыши', 'Если курсор движется рывками на глянцевом столе, положите под мышь коврик. Сопоставьте его размеры со свободным местом.'),
    'stand': ('Приподнять ноутбук на рабочем месте', 'Когда ноутбук служит вторым экраном, подберите подставку под его диагональ и вес. Для долгого набора текста пригодится отдельная клавиатура.'),
    'hub': ('Освободить порты для периферии', 'Если клавиатура и мышь занимают нужные порты, подключите их через USB-концентратор. Проверьте разъём компьютера и питание подключаемых устройств.'),
    'monitor': ('Открыть документы на отдельном экране', 'Если окно программы занимает весь экран ноутбука, вынесите инструкцию или изображение на монитор. Сверьте видеовыход, вход дисплея и разрешение.'),
    'hdmi': ('Передать изображение по HDMI', 'При наличии HDMI на обоих устройствах выберите кабель по длине и требуемому режиму изображения. Проверьте комплектацию дисплея.'),
    'headset': ('Разговаривать, не включая колонки', 'Если микрофон улавливает звук динамиков или переговоры коллег, используйте гарнитуру. Сверьте тип подключения с рабочим компьютером.'),
    'camera': ('Добавить видео к звонку', 'Если у рабочего экрана нет подходящей камеры, поставьте внешнюю веб-камеру. Сверьте крепление, разъём и поддержку ОС.'),
    'lan': ('Подключить оборудование к проводной сети', 'Чтобы передавать данные по кабелю, проверьте порты Ethernet на обоих концах и расстояние до сетевой розетки или коммутатора.'),
    'switch': ('Подключить несколько устройств к одной сети', 'Если в помещении заканчиваются сетевые порты, добавьте коммутатор. Проверьте число портов, их скорость и требования к управлению.'),
    'adapter': ('Добавить сетевой порт к ноутбуку', 'Для подключения к Ethernet с ноутбука без RJ45 проверьте совместимость USB-адаптера с разъёмом компьютера и его ОС.'),
    'ups': ('Сохранить работу при отключении питания', 'Если питание кратковременно пропадает, ИБП даст время завершить работу. Рассчитайте нагрузку, проверьте выходные розетки и время автономной работы.'),
    'disk': ('Сохранить отключаемую копию файлов', 'После записи копии отключите внешний диск. Если исходные файлы будут удалены, останется отдельный экземпляр. Сверьте ёмкость и интерфейс.'),
    'flash': ('Передать файлы без общей сети', 'Для согласованной передачи документов между ПК запишите их на флешку. Сверьте USB-порт, объём и правила организации по съёмным носителям.'),
    'nas': ('Хранить рабочие копии в сетевой папке', 'Чтобы несколько рабочих мест обращались к одному архиву, настройте сетевое хранилище и права доступа. Проверьте ёмкость и наличие дисков в комплекте.'),
    'scanner': ('Оцифровать бумажные оригиналы', 'Чтобы сохранить договор или подписанный лист в электронном архиве, отсканируйте оригинал. Сверьте формат бумаги и поддержку ОС.'),
    'printer': ('Получить бумажный экземпляр документа', 'Когда нужен экземпляр для подписи или выдачи на руки, подберите принтер для своего формата, объёма печати и ОС.'),
    'shredder': ('Уничтожить черновики после обработки', 'Если копии документа больше не нужны, измельчите их перед утилизацией. Сверьте класс уничтожения, допустимое число листов и сроки хранения оригиналов.'),
    'laminator': ('Защитить распечатанную памятку', 'Чтобы инструкция выдержала ежедневное использование, заламинируйте лист. Сверьте ширину подачи и толщину пакета.'),
    'cutter': ('Подрезать распечатки по разметке', 'Если на листе несколько ярлыков или пропусков, отделите их резаком. Сверьте длину реза и допустимое число листов.'),
    'backup': ('Настроить копирование файлов по расписанию', 'Чтобы копии рабочих файлов создавались регулярно, настройте задание на совместимом компьютере. Выберите место хранения и проверьте восстановление.'),
    'ocr': ('Извлечь текст из сканов', 'Чтобы находить слова в отсканированном документе, обработайте его программой распознавания. Проверьте язык документа, условия лицензии и ОС.'),
    'ticket': ('Передать обращение ответственному', 'Если восстановление или настройку ведут несколько сотрудников, оформите заявку с исполнителем и сроком. Проверьте условия помесячной или годовой оплаты.'),
    'slides': ('Переключать слайды во время выступления', 'Когда демонстрация идёт с компьютера у экрана, переключайте слайды с пульта. Сверьте способ подключения и питание.'),
}
# Ordered by how directly the purchase serves the workflow. Extra tasks supply
# reserves when a buyer has already selected an ancestor in the same workflow.
PLANS = {
 'keyboard':'mouse pad stand hub monitor', 'mouse':'pad keyboard stand hub monitor',
 'pad':'mouse keyboard stand monitor hub', 'stand':'keyboard mouse monitor hub pad',
 'hub':'keyboard mouse flash headset camera', 'monitor':'hdmi stand keyboard mouse camera',
 'hdmi':'monitor slides stand camera headset', 'headset':'camera hub monitor stand lan',
 'camera':'headset hub monitor lan stand', 'lan':'switch adapter nas ups printer',
 'switch':'lan adapter ups nas ticket printer', 'adapter':'lan switch hub nas monitor',
 'ups':'backup disk nas ticket monitor switch lan', 'disk':'backup nas ups flash ticket scanner hub',
 'flash':'hub disk backup scanner printer', 'nas':'disk ups lan switch backup adapter ticket scanner',
 'scanner':'ocr disk printer shredder nas', 'printer':'ink toner drum scanner cutter laminator shredder ocr',
 'shredder':'scanner ocr disk nas printer', 'laminator':'film cutter printer layout binder scanner shredder',
 'cutter':'printer laminator binder layout shredder scanner', 'backup':'disk nas ups flash ticket',
 'ocr':'scanner printer disk nas shredder', 'ticket':'headset monitor camera keyboard mouse',
 'slides':'hdmi monitor headset camera stand',
 'backup_module':'backup disk nas ups ticket lan switch flash', 'ink':'printer cutter laminator layout binder shredder',
 'drum':'printer toner shredder cutter binder laminator', 'toner':'printer shredder cutter binder laminator', 'internal_disk':'nas ups disk backup lan switch ticket',
 'battery':'slides mouse pad hdmi monitor aa_keyboard', 'aa_keyboard':'mouse pad stand hub monitor',
 'usbprint':'printer scanner hub cutter binder laminator shredder ocr',
 'disk_cable':'disk hub backup nas flash ups', 'training':'headset camera monitor slides ticket',
 'security':'backup nas ups ticket disk','sign':'scanner disk shredder ocr printer',
 'film':'laminator cutter printer layout binder scanner shredder', 'binder':'comb cover printer cutter layout scanner shredder',
 'comb':'binder cover printer cutter shredder', 'cover':'binder comb printer cutter shredder',
 'layout':'monitor printer scanner disk cutter binder',
 'meeting':'camera headset monitor lan hub','office':'scanner disk printer slides keyboard',
 'remote':'headset lan monitor ups ticket','os':'keyboard mouse ups nas monitor',
 'log':'nas backup ups ticket disk lan switch',
}

# These relationships depend on the exact hardware or licence. A different
# item in the same category must not be offered as an equivalent accessory.
EXACT_TARGETS = {
    ('backup_module', 'backup'): {'339685'},
    ('internal_disk', 'nas'): {'489030', '540315'},
    ('usbprint', 'printer'): {'146454', '363868'},
    ('usbprint', 'scanner'): {'432933'},
    ('disk_cable', 'disk'): {'256290'},
    ('battery', 'slides'): {'423942', '423943'},
    ('battery', 'mouse'): {'515719'},
    ('battery', 'aa_keyboard'): {'511033'},
}

PAIR_COPY = {
    ('backup_module', 'lan'): ('Передавать копии в сетевую папку', 'Если архив хранится на сетевом ресурсе, подключите рабочую станцию по Ethernet. Проверьте маршрут, права на запись и длину кабеля.'),
    ('backup_module', 'switch'): ('Выделить порт для хранилища резервных копий', 'Если сетевому хранилищу и компьютеру не хватает портов в локальной сети, подберите коммутатор по скорости и числу подключений.'),
    ('backup_module', 'flash'): ('Взять с собой инструкции по восстановлению', 'Сохраните на отдельной флешке инструкцию и разрешённые к переносу файлы конфигурации. Ключи доступа храните по правилам организации.'),
    ('battery', 'slides'): ('Использовать AA в пульте для презентаций', 'В A4Tech LP15 устанавливается одна батарейка AA. Такой пульт пригодится, если докладчик переключает слайды вдали от компьютера.'),
    ('battery', 'mouse'): ('Подключить беспроводную мышь с питанием от AA', 'Если нужна беспроводная мышь, Logitech B170 использует одну батарейку AA. Проверьте комплект и наличие свободного USB-порта для приёмника.'),
    ('battery', 'pad'): ('Подготовить стол для беспроводной мыши', 'Если батарейки покупаете для оптической мыши, а на глянцевом столе скачет указатель, положите под неё коврик.'),
    ('battery', 'hdmi'): ('Вывести слайды на экран переговорной', 'Если батарейка нужна для пульта докладчика, проверьте и подключение экрана. При наличии HDMI на обоих устройствах подберите кабель нужной длины.'),
    ('backup_module', 'backup'): ('Установить базовую программу для модуля', 'Для работы этого модуля нужна подходящая редакция Handy Backup. Проверьте действующую лицензию и версию программы перед покупкой второй лицензии.'),
    ('ink', 'printer'): ('Использовать запас чернил GI-490', 'Если подбираете ещё одно МФУ под имеющиеся чернила GI-490, у Canon PIXMA G3410 используется эта серия. Сверьте обозначение на флаконе.'),
    ('toner', 'printer'): ('Использовать имеющийся картридж PC-211P', 'Если парк принтеров использует PC-211P, Pantum P2516 подходит под этот расходный материал. Сверьте маркировку картриджа перед заказом.'),
    ('internal_disk', 'nas'): ('Установить диск в сетевое хранилище', 'Для диска WD Red Plus 4 ТБ сверьте артикул WD40EFPX и ревизию со списком совместимости выбранной модели Synology.'),
    ('disk_cable', 'disk'): ('Подключить переносной диск к USB-C', 'У кабеля со стороны диска разъём USB 3.0 Micro-B. Если покупаете накопитель, сверьте порт и артикул ADATA HD710 Pro в карточке.'),
    ('hub', 'flash'): ('Оставить доступный порт для переноса файлов', 'Если разъёмы компьютера заняты, вставьте флешку в свободный порт концентратора. Сверьте тип разъёма и требуемую скорость.'),
    ('camera', 'headset'): ('Убрать эхо во время видеозвонка', 'Чтобы собеседники не слышали звук из ваших колонок, используйте наушники с микрофоном. Проверьте, какие разъёмы останутся свободными после подключения камеры.'),
    ('scanner', 'shredder'): ('Уничтожить ненужные бумажные копии', 'Проверьте читаемость скана и сроки хранения бумаги. Черновики, которые можно утилизировать, пропустите через шредер.'),
    ('shredder', 'scanner'): ('Снять копию перед уничтожением бумаги', 'Когда срок хранения бумажного экземпляра истёк, а его содержание ещё понадобится, отсканируйте лист и проверьте файл до утилизации.'),
    ('disk', 'scanner'): ('Пополнить архив бумажными документами', 'Если архив на диске включает бумажные договоры, отсканируйте оригиналы на компьютере и сохраните файлы на накопитель.'),
    ('ups', 'switch'): ('Поддерживать локальную сеть при отключении света', 'Если ИБП питает рабочую группу, предусмотрите питание сетевого коммутатора. Проверьте розетки, нагрузку и время работы при общей нагрузке.'),
    ('disk_cable', 'hub'): ('Оставить свободный порт для внешнего диска', 'Подключите клавиатуру и мышь через концентратор, а диск оставьте на отдельном порту нужной скорости. Сверьте разъёмы компьютера.'),
    ('internal_disk', 'switch'): ('Подключить NAS и рабочие места к общей сети', 'Если для хранилища с этим диском нет свободного сетевого порта, добавьте коммутатор. Сопоставьте скорость портов и объём резервных копий.'),
    ('log', 'lan'): ('Передавать журналы на отдельный сервер', 'Если рабочая станция отправляет события на сервер по локальной сети, проверьте проводное подключение и подберите патч-корд нужной длины.'),
    ('film', 'scanner'): ('Перенести бумажный оригинал в макет', 'Когда для памятки есть только бумажный чертёж или схема, отсканируйте оригинал перед версткой и ламинированием тиража.'),
    ('internal_disk', 'disk'): ('Держать отдельную копию за пределами NAS', 'Если основной диск находится внутри сетевого хранилища, внешний накопитель можно отключить после копирования. Проверьте ёмкость, права и возможность восстановления.'),
    ('nas', 'scanner'): ('Пополнять сетевой архив сканами', 'Сканируйте договоры на рабочем компьютере и сохраняйте файлы в сетевую папку с правами доступа. Проверьте формат оригиналов и ОС.'),
    ('switch', 'printer'): ('Подключить принтер для рабочей группы', 'Если нескольким сотрудникам нужен общий принтер, подключите модель с Ethernet к свободному порту коммутатора. Проверьте длину кабеля и настройки доступа.'),
    ('switch', 'ticket'): ('Учитывать подключения и сетевые неисправности', 'Когда несколько сотрудников обслуживают сеть, заведите заявку на новый порт или неисправный канал. Укажите рабочее место и номер порта.'),
    ('nas', 'ticket'): ('Назначить ответственного за восстановление', 'Если доступ к общему хранилищу пропал, зарегистрируйте обращение с владельцем папки и ответственным за восстановление.'),
    ('nas', 'ups'): ('Дать хранилищу время на завершение работы', 'При кратком отключении электричества ИБП поддержит питание NAS. Подберите мощность и проверьте поддержку автоматического завершения работы.'),
    ('disk', 'backup'): ('Записывать копии на внешний диск по расписанию', 'Настройте расписание, пока накопитель подключён к рабочему ПК. После копирования проверьте восстановление файла и отключите диск.'),
    ('binder', 'printer'): ('Напечатать страницы для брошюры', 'Для тиража инструкций подберите принтер под формат листов и объём работы. Оставьте поля со стороны отверстий.'),
    ('cutter', 'shredder'): ('Утилизировать обрезки с персональными данными', 'На полосках от тиража иногда остаются имена или номера. Для таких обрезков подберите шредер по требуемому классу уничтожения.'),
    ('laminator', 'cutter'): ('Подготовить вкладыши под размер пакета', 'Разрежьте лист с несколькими памятками до ламинирования. Оставьте вокруг каждой памятки край для запаивания по инструкции к пакетам.'),
    ('cutter', 'binder'): ('Скрепить подрезанные страницы', 'Чтобы выдать методичку единым комплектом, выровняйте листы резаком, затем пробейте и скрепите блок. Сверьте формат и толщину стопы.'),
}


def enabled(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='nested_products'").fetchone())


def nested_cards(db, sku, excluded):
    base = db.execute('SELECT role, film_ok FROM nested_products WHERE sku=?', (sku,)).fetchone()
    if not base or base[0] not in PLANS:
        return []
    base_role, film_ok = base
    roles = PLANS[base_role].split()
    if sku in {'423942','423943','515719','511033'}:
        roles.insert(0,'battery')
    if sku in {'489030','540315'}:
        roles.insert(0,'internal_disk')
    if sku == '146454':
        roles = ['ink','cutter','laminator','binder','shredder','ocr']
    placeholders = ','.join('?' for _ in roles)
    path = tuple(sorted(excluded | {sku}))
    path_marks = ','.join('?' for _ in path)
    used_roles = {r for r, in db.execute(
        f'SELECT DISTINCT role FROM nested_products WHERE sku IN ({path_marks})', path)}
    roles.sort(key=lambda role: role in used_roles)
    rows = db.execute(
        f'SELECT n.role,o.id,o.name,o.url,n.film_ok,n.ethernet,n.usb,n.facts FROM nested_products n JOIN offers o ON o.id=n.sku '
        f'WHERE o.available=1 AND n.role IN ({placeholders}) '
        f'AND n.family NOT IN (SELECT family FROM nested_products WHERE sku IN ({path_marks})) '
        'ORDER BY n.priority,o.id', [*roles,*path])
    inventory = {}
    if base_role == 'printer':
        for kind, supply in db.execute('SELECT role,supply FROM printer_supplies WHERE printer=?', (sku,)):
            inventory.setdefault(kind,set()).add(supply)
    elif base_role in ('ink','toner','drum'):
        printers = {p for p, in db.execute('SELECT printer FROM printer_supplies WHERE supply=?',(sku,))}
        inventory['printer'] = printers
        if base_role == 'drum':
            inventory['toner'] = {item for p in printers for item, in db.execute(
                "SELECT supply FROM printer_supplies WHERE role='toner' AND printer=?", (p,))}
    candidates = defaultdict(list)
    for role, item, name, url, target_film_ok, ethernet, usb, facts in rows:
        allowed = EXACT_TARGETS.get((base_role, role))
        if (role in ('ink','toner','drum') or (base_role in ('ink','toner','drum') and role=='printer')) and item not in inventory.get(role,set()):
            continue
        if base_role == 'hub' and role in {'keyboard','mouse','flash','headset'} and not usb:
            continue
        if base_role in ('lan','switch') and role == 'printer' and not ethernet:
            continue
        if item in excluded or (allowed is not None and item not in allowed):
            continue
        if role == 'backup' and item != '339685':
            continue
        if role == 'film' and (not film_ok or item != '398732'):
            continue
        if base_role == 'film' and role == 'laminator' and (sku != '398732' or not target_film_ok):
            continue
        candidates[role].append(dict(id=item, name=name, url=url, facts=facts))
    cards = []
    tasks_shown = 0
    for role in roles:
        models = candidates[role]
        if not models:
            continue
        task, reason = PAIR_COPY.get((base_role, role), TASKS[role])
        if role == 'ink':
            for model in models:
                cards.append(dict(**model, task='Чернила Canon GI-490', reason=reason, kind='g3410_ink'))
        else:
            card = dict(**models[0], task=task, reason=reason, kind='nested_task', other_models=models[1:])
            if role == 'aa_keyboard':
                card["source"] = AA_KEYBOARD_SOURCE
            cards.append(card)
        tasks_shown += 1
        if tasks_shown == 4:
            break
    return cards

"""Buyer workflows around the products that appear as first-level additions."""
import re

from workflow_addons import (
    ANYDESK_ACCESS, CRYPTOARM, CSP, HANDY, HELPDESK, TSP, HELP_TICKET, KEYBOARD, LOCAL_DISK,
    NAS, NETWORK_LINK, PANTUM, SEGMENT, UPS, WEBCAM, WINDOWS_LOGS, select_workflow,
)


BACKUP = ('backup_app', 'Копировать файлы по расписанию',
          'Если копии делают вручную и забывают, настройте расписание на ПК с Windows. '
          'Для отключаемого диска запускайте копирование, пока он подключён.', HANDY)
OCR = ('ocr', 'Искать текст в сканах',
       'Распознайте текст на отсканированных страницах, чтобы найти документ по словам и скопировать нужный фрагмент. '
       'Поставка предназначена для Windows.', 'https://pdf.contentai.ru/')
PAPER_SCAN = ('scanner', 'Оцифровать бумажные оригиналы',
              'Если документы ещё на бумаге, отсканируйте их перед отправкой или архивированием. Сверьте драйвер сканера с ОС.')
PAPER_PRINT = ('printer', 'Распечатать копию документа',
               'Если получателю нужен бумажный экземпляр, распечатайте сохранённую страницу на A4. Сверьте драйвер принтера с ОС.', PANTUM)
PAPER_DISPOSAL = ('shredder', 'Уничтожить ненужные черновики',
                  'Черновики с персональными данными можно измельчить перед утилизацией. Бумажные оригиналы, которые ещё нужны, храните отдельно.')
VIDEO = ('webcam', 'Показать лицо или предмет на звонке',
         'Если камера ноутбука направлена неудобно, поставьте внешнюю веб-камеру напротив себя. Нужен USB-порт и поддержка ОС.', WEBCAM)
HEADSET = ('headset', 'Разговаривать без звука из колонок',
           'Используйте микрофон и наушники для разговора, если в помещении слышны колонки или чужие звонки. Нужен USB-A.')
MORE_PORTS = ('hub', 'Освободить прямые USB-порты',
              'Перенесите мышь и клавиатуру на концентратор, чтобы оставить порты компьютера для устройств, требующих прямого подключения. '
              'Сверьте разъём и питание.')
SCREEN = ('monitor', 'Держать материалы перед глазами',
          'Если приходится переключать окна, держите беседу или презентацию на одном экране, а материалы на другом. '
          'Проверьте свободный видеовыход HDMI.')
HDMI = ('hdmi', 'Подключить экран или проектор',
        'Когда у источника и дисплея есть HDMI, подключите их кабелем нужной длины. Проверьте, какой кабель уже есть в комплекте.')
NIC = ('nic', 'Добавить Ethernet к ноутбуку',
       'Если у ноутбука нет RJ45, используйте сетевой адаптер через USB. Сверьте разъём и наличие драйвера для ОС.')
MOUSE = ('mouse', 'Управлять курсором без тачпада',
         'Если неудобно выделять ячейки или работать с документом на тачпаде, подключите отдельную мышь. Нужен свободный USB-порт.')
MOUSEPAD = ('mousepad', 'Сделать ход мыши ровнее',
            'Если датчик мыши теряет указатель на глянцевом столе, коврик даст ей отдельную поверхность.')
STAND = ('stand', 'Приподнять экран ноутбука',
         'Если ноутбук стоит слишком низко, положите его на подставку и пользуйтесь отдельной клавиатурой. Проверьте размер и устойчивость.')
FLASH = ('flash', 'Перенести файл на другой компьютер',
         'Если нет доступа к общей папке, перенесите небольшой файл на USB-накопителе. Для рабочих документов следуйте правилам организации.')
REMOTE = ('remote_session', 'Помочь сотруднику на его компьютере',
          'Если звонка недостаточно, согласуйте сеанс удалённой помощи и подключитесь к рабочему столу сотрудника.', ANYDESK_ACCESS)
CSP_LICENSE = ('csp', 'Установить криптопровайдер на рабочем месте',
               'Если подходящей действующей лицензии КриптоПро CSP 5.0 ещё нет, подберите её на рабочее место. '
               'Проверьте версию и требования вашего сценария подписи.', CSP)
SIGN_APP = ('cryptoarm', 'Подписывать файлы в отдельном приложении',
            'КриптоАРМ ГОСТ пригодится, если нужен интерфейс для подписи файлов. Для ГОСТ требуется КриптоПро CSP, '
            'а для неизвлекаемого ключа проверьте поддерживаемую сборку и режим токена.', CRYPTOARM)


def secondary_edges(base, category, raw):
    name = base['name'].casefold()
    group = base.get('group_id')
    if category == '90092' and 'usb' in raw.casefold():
        work = [BACKUP, NAS, UPS, HELP_TICKET]
        if '/ahd710p-' not in base['url'].casefold():
            return work
        return [BACKUP, NAS, UPS, ('hd710_cable', 'Подключить диск к USB‑C',
                'Если у ПК только USB‑C, проверьте модель и порт диска. Этот кабель подходит для разъёма USB 3.0 Micro‑B.', 'https://www.adata.com/consumer/category/portable-storage/478/'), FLASH]
    if category == '94641' and name.startswith('сканер '):
        return [OCR, LOCAL_DISK, PAPER_DISPOSAL, PAPER_PRINT, BACKUP]
    if category == '82833' and 'презентер' in name:
        if 'a4tech' in name and 'lp15' in name:
            battery = ('aa', 'Запасная батарейка для пульта',
                       'Если предстоит длинное выступление, возьмите запасную щелочную батарейку AA (LR6). '
                       'У A4Tech LP15 используется один элемент.', 'https://www.a4tech.com/product.aspx?id=215')
            return [battery, HDMI, SCREEN, HEADSET, MORE_PORTS]
        return [HDMI, SCREEN, HEADSET, MORE_PORTS]
    if category == '62564' and group == '186417' and 'awareness' in name:
        endpoint = ('epp', 'Защитить компьютеры во время обычной работы',
                    'Курс развивает навыки сотрудников. Если рабочие ПК ещё не защищены, подберите лицензии по количеству и ОС устройств.')
        return [endpoint, HELP_TICKET, VIDEO, BACKUP, WINDOWS_LOGS]
    if category == '82080' and name.startswith('ибп '):
        monitor = ('monitor', 'Проверить состояние компьютера на месте',
                   'Если после отключения сети нужен доступ к локальной консоли, подключите экран к видеовыходу компьютера. Проверьте HDMI.')
        return [monitor, LOCAL_DISK, NETWORK_LINK, HELP_TICKET, NAS]
    if category == '97732' and name.startswith('шредер '):
        record = ('helpdesk', 'Зафиксировать заявку на уничтожение',
                  'Если в компании ведут учёт утилизации, оформите внутреннюю заявку с ответственным. '
                  'Для облачной системы проверьте, какие данные разрешено вносить.', HELPDESK)
        return [PAPER_SCAN, OCR, LOCAL_DISK, record, NAS]
    if category == '687' and group == '413744' and 'рутокен эцп 3.0 3120' in name:
        archive = ('disk', 'Отдельно сохранить подписанные документы',
                   'Храните вместе документ и отсоединённую подпись, если она есть. Используйте внешний диск для готовых файлов.')
        timestamp = ('tsp', 'Добавить метку времени к подписи',
                     'Если её требует регламент, проверьте поддержку TSP в приложении и доступ к службе меток времени. '
                     'Поставка предназначена для организации и рабочего места Windows.', TSP)
        return [CSP_LICENSE, SIGN_APP, PAPER_SCAN, archive, timestamp, NAS]
    if category == '687' and group == '22181' and 'tsp client' in name:
        app = ('cryptoarm', 'Подписывать с меткой времени',
               'Если регламент требует метку времени, выберите приложение с поддержкой TSP. '
               'КриптоАРМ также требует подходящих компонентов и доступа к службе меток времени.', CRYPTOARM)
        return [CSP_LICENSE, app, NAS, PAPER_SCAN, LOCAL_DISK]
    if category == '80081' and 'патч-корд' in name and re.search(r'rj-?45', name):
        return [SEGMENT, NIC, UPS, NAS, HELP_TICKET]
    if category == '88831' and name.startswith('гарнитура '):
        return [VIDEO, MORE_PORTS, NETWORK_LINK, SCREEN]
    if category == '80843' and name.startswith('монитор '):
        return [HDMI, KEYBOARD, MOUSE, MORE_PORTS]
    if category == '98190' and name.startswith('сетевое хранилище '):
        # A separate, disconnected copy remains useful even with the NAS online.
        if 'synology diskstation ds124' in name or 'synology diskstation ds223j' in name:
            model = 'DS124' if 'ds124' in name else 'DS223j'
            compatibility = ('https://www.synology.com/en-us/compatibility?category=hdds_no_ssd_trim'
                             f'&display_brand=other&filter_brand=Western+Digital&filter_size=4TB&model={model}&search_by=products')
            drive = ('nas_disk', 'Подобрать диск для отсека NAS',
                     'Synology указывает WD40EFPX 4 ТБ в списке совместимости. '
                     'Проверьте аппаратную ревизию и прошивку диска перед покупкой.', compatibility)
            return [drive, UPS, NETWORK_LINK, LOCAL_DISK, BACKUP]
        return [BACKUP, UPS, NETWORK_LINK, LOCAL_DISK]
    if category == '90395' and name.startswith('флешка '):
        return [BACKUP, LOCAL_DISK, NAS, UPS, NETWORK_LINK]
    if category == '2942' and group == '325799' and name.startswith('helpdeskeddy '):
        return [REMOTE, HEADSET, WINDOWS_LOGS, BACKUP]
    if category == '3205' and group == '14056' and 'windows agent' in name:
        logs = ('nas', 'Хранить отдельную копию выгрузок',
                'Если сборщик умеет экспортировать журналы, сохраните архив в защищённой сетевой папке. Проверьте права доступа и объём.')
        return [HELP_TICKET, logs, NETWORK_LINK, UPS]
    if category == '85741' and name.startswith('коммутатор ') and '802.1Q' in raw:
        return [NETWORK_LINK, NIC, UPS, NAS, HELP_TICKET]
    if category == '89623' and ('g-lens 2593' in name or 'ok-c008fh' in name or 'pk-920h' in name):
        return [HEADSET, NETWORK_LINK, MORE_PORTS, SCREEN]
    if category == '84206' and name.startswith('usb-концентратор '):
        return [KEYBOARD, MOUSE, FLASH, HEADSET]
    if category == '93995' and re.search(r'\bp2516\b', name):
        usb = ('usbb', 'Подключить принтер по USB',
               'Если кабеля нет в комплекте, подключите принтер с USB-B к компьютеру с USB-A. Проверьте разъёмы и длину.', PANTUM)
        finish = ('laminator', 'Заламинировать часто используемую памятку',
                  'Если распечатку регулярно берут в руки, поместите лист в пакет для ламинирования подходящего формата.')
        cutter = ('cutter', 'Ровно разрезать распечатанный лист',
                  'Если на листе несколько ярлыков или памяток, разрежьте их по меткам. Проверьте длину реза.')
        toner = ('toner', 'Заменить картридж при выработке тонера',
                 'Если тонер закончится на серии документов, используйте картридж PC‑211P для P2516. '
                 'Сверьте маркировку текущего картриджа.', 'https://www.pantum.ru/options-and-supplies/kartridzh-pc-211p/')
        return [toner, usb, PAPER_SCAN, finish, cutter]
    if category == '82833' and name.startswith('клавиатура '):
        return [MOUSE, MOUSEPAD, STAND, MORE_PORTS]
    if group == '442025' and base.get('role') == 'Подписка' and 'подписка 1 гб на 1 месяц' in name:
        return [NAS, LOCAL_DISK, UPS, HELP_TICKET, NETWORK_LINK]
    return []


def second_level_addons(db, base, category, raw, excluded):
    edges = secondary_edges(base, category, raw)
    cards = select_workflow(db, edges, excluded) if edges else []
    # Preserve the specific accessory for the selected device when it was
    # already visible alongside more general equipment on the previous page.
    direct_roles = {"89623": "headset", "93995": "toner", "98190": "nas_disk"}
    direct_tasks = {edge[1] for edge in edges if edge[0] == direct_roles.get(category)}
    for card in cards:
        if card.get("task") in direct_tasks:
            card["direct_complement"] = True
    return cards

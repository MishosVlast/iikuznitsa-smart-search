"""Catalog-backed complements for documented buyer workflows."""
import re

from hardware_addons import ethernet_patch_cord, wired_usb_headset
from office_addons import catalog_candidates, matches


CLOUD_BACKUP = 'https://docs.cyberprotect.ru/ru-RU/CyberBackupCloud/26.07/user/selecting-destination.html'
POSTGRES_BACKUP = 'https://docs.cyberprotect.ru/ru-RU/CyberBackupCloud/26.07/user/backup-postgres.html'
CLOUD_LICENSE = 'https://docs.cyberprotect.ru/ru-RU/CyberBackupCloud/25.11/integration/licensing.html'
ANYDESK_ALIAS = 'https://support.anydesk.com/docs/anydesk-id-and-alias'
ANYDESK_ACCESS = 'https://support.anydesk.com/docs/unattended-access'
ANYDESK_CONNECTIONS = 'https://support.anydesk.com/docs/what-are-concurrent-connections'
RSYSLOG = 'https://www.rsyslog.com/windows-agent/edition-comparison/'
HELPDESK = 'https://support.helpdeskeddy.com/ru/knowledge_base/art/387/cat/53/'
TSP = 'https://cryptopro.ru/products/pki/tsp/client'
CSP = 'https://cryptopro.ru/faq/how-to-buy'
TOKEN = 'https://kb.rutoken.ru/pages/viewpage.action?pageId=86049306'
CRYPTOARM = 'https://cryptoarm.ru/products/cryptoarm-gost/'
HANDY = 'https://www.handybackup.ru/backup-comparisons.shtml'
ASAP = 'https://support.kaspersky.ru/ASAP/1.0/ru-RU/231870.htm'
SYN124 = 'https://www.synology.com/en-global/products/DS124'
VLAN = 'https://www.tp-link.com/es/support/faq/924/'
PANTUM = 'https://global.pantum.com/product-center/1517379299926126593.html'
WEBCAM = 'https://defender.ru/catalog/webcams/13833'


# The category narrows the lookup, then the named role verifies the remaining
# evidence. Role keys are internal and do not appear in the storefront.
ROLE_CATEGORIES = {
    'disk': '90092', 'nas': '98190', 'nas_two_bays': '98190', 'ups': '82080', 'server_ups': '82080',
    'ethernet': '80081', 'hdmi': '80081', 'usbb': '80081', 'nic': '80081',
    'hub': '84206', 'flash': '90395', 'keyboard': '82833', 'mouse': '82833', 'mousepad': '84502',
    'headset': '88831', 'monitor': '80843', 'webcam': '89623', 'stand': '83741',
    'switch': '85741', 'printer': '93995', 'scanner': '94641', 'shredder': '97732',
    'backup_app': '1033', 'cyber_server': '1033', 'cyber_station': '1033', 'quota': '1033', 'helpdesk': '2942',
    'rsyslog': '3205', 'remote_session': '327030', 'ocr': '127', 'awareness': '62564', 'epp': '650',
    'csp': '687', 'cryptoarm': '687', 'tsp': '687', 'remote': '327030',
    'nas_disk': '78997', 'aa': '84437', 'toner': '94694', 'hd710_cable': '80081', 'laminator': '97635', 'cutter': '97682',
}


def fits(role, name, attrs, description):
    title = name.casefold()
    licenses = attrs.get('Тип лицензии', ())
    full = 'Полная версия' in licenses or 'Full' in licenses
    specs = f'{name} {description}'
    if role == 'disk':
        return matches('90092', name, attrs, description)
    if role in {'nas', 'nas_two_bays'}:
        return bool({'SMB', 'SMB/CIFS'} & attrs.get('Сетевые сервирсы', set())) and (
            role == 'nas' or '2' in attrs.get('Количество отсеков', ()))
    if role in {'ups', 'server_ups'}:
        minimum = 800 if role == 'server_ups' else 300
        topology = 'С двойным преобразованием (online)' if role == 'server_ups' else 'Интерактивный (line-interactive)'
        return topology in attrs.get('Тип ИБП', ()) and any(
            value.isdecimal() and int(value) >= minimum for value in attrs.get('Эффективная мощность', ()))
    if role == 'ethernet':
        return ethernet_patch_cord(name)
    if role == 'hdmi':
        return title.startswith('gopower ') and description.count('HDMI') == 2 and 'штекер (папа)' in description and bool(
            re.search(r'\bHDMI\s*\(m\)\s*-\s*HDMI\s*\(m\)', name, re.I))
    if role == 'usbb':
        return ('USB 2.0' in description and description.count('штекер (папа)') == 2
                and 'Type-A' in description and 'Type-B' in description)
    if role == 'nic':
        return bool(re.search(r'кабель-адаптер USB3\.1/3\.0--->RJ-45 2\.5G Ethernet', name, re.I))
    if role == 'hub':
        return bool(re.search(r'(?<!\d)[4-8]\s*×\s*USB\s*[23]', description, re.I))
    if role == 'flash':
        return attrs.get('Ёмкость') == {'32'} and any(v.startswith('USB') for v in attrs.get('Интерфейс', ()))
    if role == 'keyboard':
        return matches('82833', name, attrs, description, home_subscription=True)
    if role == 'mouse':
        return attrs.get('Тип устройства') == {'Мышь'} and any(v.startswith('USB') for v in attrs.get('Интерфейс', ()))
    if role == 'mousepad':
        return title.startswith('коврик для мыши')
    if role == 'headset':
        return wired_usb_headset(attrs)
    if role == 'monitor':
        return 'FullHD' in attrs.get('Разрешение экрана', ()) and 'HDMI' in attrs.get('Интерфейсы', ())
    if role == 'webcam':
        return 'defender g-lens 2593' in title or 'oklick ok-c008fh' in title or 'a4tech pk-920h' in title
    if role == 'stand':
        return title.startswith('подставка ') and bool(attrs.get('Максимальная диагональ')) and 'вентилятор' not in description
    if role == 'switch':
        return 'IEEE 802.1Q' in attrs.get('УправлениеVLAN', ()) and bool(re.search(r'\btl-sg10[58]e\b', title))
    if role == 'printer':
        return matches('93995', name, attrs, description)
    if role == 'scanner':
        return matches('94641', name, attrs, description)
    if role == 'shredder':
        return title.startswith('шредер ') and bool(re.search(r'\b[PР]-4\b', specs, re.I))
    if role == 'backup_app':
        return full and (
            'handy backup (лицензии), стоимость 1 лицензии версии standard' in title
            or 'uranium backup (лицензии версии base)' in title
        ) and bool(re.search(r'Минимальная покупка: от 1(?: до 1)? шт\.', description))
    if role == 'cyber_station':
        return full and 'кибер бэкап облачный' in title and title.endswith('лицензия для рабочей станции')
    if role == 'cyber_server':
        return full and 'кибер бэкап облачный' in title and title.endswith('лицензия для физического сервера')
    if role == 'quota':
        return 'Подписка' in licenses and 'кибер бэкап облачный (подписка 1 гб на 1 месяц)' in title
    if role == 'helpdesk':
        return full and title.startswith('helpdeskeddy (лицензия онлайн версия)') and bool(re.search(r'при оплате на (?:1 месяц|1 год)', title))
    if role == 'rsyslog':
        return full and bool(re.search(r'rsyslog \(лицензия windows agent\), (?:basic|professional|enterprise)\s*$', title))
    if role == 'ocr':
        return full and 'finereader 15 standard (лицензия standalone на 1 год)' in title
    if role == 'awareness':
        return full and 'automated security awareness platform (лицензия)' in title and (
            attrs.get('Срок действия') == {'12 мес.'} and 'от 5 до 9 шт.' in description)
    if role == 'epp':
        return matches('650', name, attrs, description)
    if role == 'csp':
        return full and title.startswith('криптопро csp 5.0: годовая лицензия на 1 рабочее место')
    if role == 'cryptoarm':
        return full and 'криптоарм гост версии 3' in title and 'на одном рабочем месте' in title and 'защищенная почта' not in title
    if role == 'tsp':
        return full and bool(re.search(r'КриптоПро TSP Client .*версии 5\.0 на одном рабочем', name))
    if role in {'remote', 'remote_session'}:
        parts = re.fullmatch(r'anydesk \(лицензия на 1 год\), (solo|standard|advanced)', title)
        return bool(full and parts and (role == 'remote_session' or parts[1] == 'standard'))
    if role == 'aa':
        return 'батарея alkaline lr6' in title
    if role == 'toner':
        return bool(re.search(r'картридж pantum pc-211p\b', title))
    if role == 'nas_disk':
        return bool(re.search(r'western digital red plus 3\.5\s+4tb', title))
    if role == 'hd710_cable':
        return 'type-c (m) micro usb 3.0 b (m)' in title
    if role == 'laminator':
        return title.startswith('ламинатор ') and bool(re.search(r'\b[aа]4\b', title))
    if role == 'cutter':
        return title.startswith('резак ') and bool(re.search(r'\b[aа]4\b', title))
    return False


# Each entry describes a different reason to buy, even when two recommended
# devices can both hold data. The accompanying copy states prerequisites.
def card_for(sku, name, url, edge):
    role, task, reason, *sources = edge
    source = sources[0] if sources else None
    if role == 'backup_app' and 'uranium backup' in name.casefold():
        source = 'https://www.uranium-backup.com/support/manual/files-folders-backup/configuring-a-files-and-folders-backup/'
    if role == 'nas_disk' and '/wd40efpx-' not in url.casefold():
        return None
    return dict(id=sku, name=name, url=url, task=task, reason=reason,
                kind='workflow_task', source=source)


def variant_label(role, name):
    if role == 'switch':
        return re.search(r'TL-SG10([58])E', name, re.I)[1] + ' портов'
    if role == 'hdmi':
        length = re.search(r'(\d+(?:[.,]\d+)?)\s*м\b', name, re.I)
        if not length:
            return None
        label = length[1].replace('.', ',') + ' м'
        version = re.search(r'\bver\.?\s*(\d+\.\d+)', name, re.I)
        return f'{label} · HDMI {version[1]}' if version else label
    return None


VARIANT_TITLES = {'switch': 'Коммутатор TP-Link Easy Smart', 'hdmi': 'Кабель GoPower HDMI–HDMI'}


def select_workflow(db, edges, excluded):
    wanted = {edge[0]: edge for edge in edges}
    categories = sorted({ROLE_CATEGORIES[role] for role in wanted})
    selected = {role: [] for role in wanted}
    used_ids = set(excluded)
    for sku, name, url, category, attrs, description in catalog_candidates(db, categories, excluded):
        if sku in used_ids:
            continue
        for role, edge in wanted.items():
            group = role in VARIANT_TITLES
            if (selected[role] and not group) or ROLE_CATEGORIES[role] != category:
                continue
            if not fits(role, name, attrs, description):
                continue
            card = card_for(sku, name, url, edge)
            if card is None:
                continue
            if group:
                label = variant_label(role, name)
                if not label or any(item['variant_label'] == label for item in selected[role]):
                    continue
                card.update(variant_group=role, variant_title=VARIANT_TITLES[role], variant_label=label)
            selected[role].append(card)
            used_ids.add(sku)
            break
        if all(selected.values()) and not any(role in VARIANT_TITLES for role in wanted):
            break
    available_groups = [cards for cards in selected.values() if cards]
    return [card for cards in available_groups[:4] for card in cards]


NETWORK_LINK = ('ethernet', 'Подключить устройство по кабелю',
                'Если оборудование стоит рядом с роутером или коммутатором, короткий Ethernet-кабель даст проводное подключение. '
                'Проверьте длину и разъёмы RJ45 на обоих устройствах.')
LOCAL_DISK = ('disk', 'Сохранить отключаемую копию',
              'Оставьте отдельную копию важных файлов на USB-диске и отключайте его после записи. Сверьте ёмкость с объёмом данных.')
NAS = ('nas', 'Хранить копии в сетевой папке',
       'Если рабочие файлы надо копировать по сети, используйте отдельное хранилище с SMB и учётной записью. Для записи нужен диск. Перед заказом проверьте, входит ли он в комплект.')
UPS = ('ups', 'Получить время при отключении света',
       'ИБП даст время корректно завершить работу при кратком отключении света. Сверьте разъёмы, мощность и время работы от батареи.')
SERVER_UPS = ('server_ups', 'Поддержать питание хоста',
              'ИБП с двойным преобразованием пригодится для физического хоста, если его мощности хватает на оборудование. '
              'Рассчитайте общую нагрузку, время работы и проверьте тип выходных разъёмов.')
HELP_TICKET = ('helpdesk', 'Назначить ответственного за сбой',
              'Если операция завершилась ошибкой, заведите заявку с исполнителем и сроком проверки. '
              'В онлайн-лицензии оплата за сотрудника, работающего с заявками.', HELPDESK)
WINDOWS_LOGS = ('rsyslog', 'Сохранить журналы Windows вне компьютера',
                'Если нужен отдельный журнал для разбора ошибок, отправляйте события Windows в действующий Syslog-сборщик. '
                'Лицензия нужна на каждый ПК с агентом.', RSYSLOG)
KEYBOARD = ('keyboard', 'Управлять компьютером с рабочего места',
            'Если для настройки нужен доступ у самого компьютера, подключите клавиатуру с цифровым блоком. Проверьте порт USB.')
SEGMENT = ('switch', 'Разделить устройства по VLAN',
           'Если нужно отделить рабочую сеть от гостевой или выделить служебные устройства, подберите коммутатор с VLAN. '
           'Ограничения между сегментами задаёт маршрутизатор или межсетевой экран.', VLAN)


def deployment_addons(db, base, query, excluded):
    """Purchases for installing and recovering Astra or operating a CSP signing service."""
    group = base.get('group_id')
    name = base['name'].casefold()
    role = base.get('role')
    if group == '121231' and role == 'Полная версия':
        power = SERVER_UPS if any('сервер' in p.casefold() for p in base.get('purpose', [])) else UPS
        install = ('flash', 'Подготовить отдельный установочный носитель',
                   'Если предусмотрена загрузка с USB, запишите образ нужной архитектуры на отдельный накопитель. '
                   'Проверьте размер образа, правила использования USB и разрешённый способ установки.')
        edges = [install, LOCAL_DISK, NAS, power]
        products = select_workflow(db, edges, excluded)
        if (re.search(r'1\.7(?:\D|$)', name) and re.search(r'[хx]86', name)
                and 'Рабочая станция' in base.get('purpose', [])
                and re.search(r'облачн\w*.{0,55}резервн|резервн\w*.{0,55}облачн', query, re.I)
                and re.search(r'разреш\w*|допустим\w*|согласован\w*', query, re.I)
                and not re.search(r'без облак|запрещ|нельзя|не разреш|не соглас|разрешен\w* ли', query, re.I)):
            cloud = ('cyber_station', 'Копировать файлы рабочей станции в разрешённое облако',
                     'Для Astra Linux SE 1.7 x86 сверьте ядро 3.0–6.14, glibc 2.17 или новее и доступ к сервису.',
                     'https://docs.cyberprotect.ru/ru-RU/CyberBackupCloud/26.07/user/supported-operating-systems-and-environments.html')
            products = select_workflow(db, [cloud], excluded) + products
        return products
    if group != '22268' or role not in {'Полная версия', 'Обновление'} or '5.0' not in name:
        return []
    if 'серверная' not in name and 'на сервере' not in name:
        return []
    client = ('cryptoarm', 'Проверить подписанный документ на отдельном рабочем месте',
              'Если сотруднику нужно открывать и проверять подписанные файлы, рассмотрите отдельную лицензию КриптоАРМ ГОСТ 3 '
              'для рабочего места. До покупки сверьте ОС, версию криптопровайдера и имеющиеся лицензии.', CRYPTOARM)
    archive = ('disk', 'Сохранить отдельную копию подписанных документов',
               'Если по политике организации разрешён съёмный диск, храните на нём копии документов и отсоединённых подписей. '
               'Не переносите закрытые ключи этим способом.')
    vault = ('nas', 'Организовать общий архив подписанных документов',
             'Если несколько сотрудников работают с подписанными файлами, разместите архив в сетевой папке с разграничением доступа. '
             'Сверьте ёмкость, наличие диска и правила хранения документов.')
    return select_workflow(db, [client, archive, vault, SERVER_UPS], excluded)


def first_level_workflow(db, base, category, excluded):
    """Fill uncovered license roles without mixing workstation and server use."""
    name = base['name'].casefold()
    group = base.get('group_id')
    role = base.get('role')
    if (group == '306539' and role == 'Полная версия'
            and (name.endswith('custom namespace), standard') or name.endswith('additional concurrent connection), advanced'))):
        support = ('headset', 'Разговаривать во время удалённой помощи',
                   'Гарнитура пригодится, если сотрудник сопровождает сеанс голосом в приложении для звонков. Нужен USB-порт.')
        screen = ('monitor', 'Держать удалённый экран и инструкции рядом',
                  'При разборе заявки откройте удалённый рабочий стол на одном экране, а инструкции на другом. Проверьте свободный HDMI.')
        if name.endswith('additional concurrent connection), advanced'):
            network = ('ethernet', 'Подключить рабочее место второго оператора по кабелю',
                       'Если дополнительный сеанс ведёт сотрудник со своего рабочего места, подключите его к проводной сети. '
                       'Проверьте длину кабеля и свободный порт RJ45.', ANYDESK_CONNECTIONS)
            return select_workflow(db, [network, support, screen, UPS], excluded)
        prerequisite = ('remote', 'Подключить основную лицензию AnyDesk Standard',
                        'Опция Custom Namespace требует подходящей основной лицензии. Standard пригодится, если его ещё нет.', ANYDESK_ALIAS)
        return select_workflow(db, [prerequisite, NETWORK_LINK, support, screen, UPS], excluded)
    if (category == '1033' and group == '442025' and role == 'Полная версия'
            and re.search(r'лицензия для (?:виртуальной машины|физического сервера|субд на базе postgre sql)\s*$', name)):
        source = POSTGRES_BACKUP if 'postgre' in name else CLOUD_BACKUP
        quota = ('quota', 'Увеличить объём облачного хранилища',
                 'Если не хватает места для копий, оцените их объём и срок хранения. Позиция тарифицируется за 1 ГБ в месяц.', CLOUD_LICENSE)
        nas = ('nas_two_bays', 'Держать копии в отдельной сетевой папке',
               'Если копии должны оставаться в вашей сети, используйте NAS с SMB и отдельной учётной записью. '
               'Сверьте ёмкость и проверьте, входят ли диски в комплект.', source)
        return select_workflow(db, [quota, nas, SERVER_UPS, HELP_TICKET, NETWORK_LINK], excluded)
    return []

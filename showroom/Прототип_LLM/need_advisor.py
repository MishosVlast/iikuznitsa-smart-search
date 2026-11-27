"""Protected routing for a first question about an unnamed product. Never proposes an SKU."""
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
import unicodedata

SYSTEM = """Ты выбираешь тему одного уточняющего вопроса консультанта по программе. Дан список обезличенных признаков реплики. X — пропущенное слово. Верни JSON {"topic":"office|security|backup|remote|unclear","proof":[номера признаков с 1]}. office — составление документов или таблиц. security — обнаружение вредоносных программ. backup — резервирование или возвращение версии данных. remote — управление другим компьютером. Оборудование само по себе не цель. Учитывай отрицания и различай цель покупки от фона. Если покупатель ещё выбирает между двумя задачами, хочет другое, или смысл потерян, верни unclear и []. Для любой иной темы приложи от одного до четырёх существующих номеров признаков, доказывающих цель. Не выдавай товар, права, цену или обещание совместимости."""
# This closed vocabulary can only express purchase purposes. Product names, numbers,
# addresses, free text and customer identifiers never reach the provider.
VOCAB={
    'документ':r'документ\w*|договор\w*|письм\w*|смет\w*|текст\w*',
    'таблица':r'таблиц\w*|таблич\w*','ячейка':r'ячейк\w*','формула':r'формул\w*|расчет\w*|пересчит\w*',
    'составлять':r'состав\w*|набир\w*|пишем|писать|вести|ведет',
    'защита':r'защит\w*|антивирус\w*','опасный':r'вредонос\w*|заражен\w*|шифроваль\w*|вирус\w*',
    'проверять':r'провер\w*|улавлив\w*|лови\w*|распозна\w*|останавлив\w*',
    'вложение':r'вложени\w*','файл':r'файл\w*|папк\w*|данны\w*','запуск':r'запуск\w*|открыти\w*',
    'копия':r'копи[ияйюе]\w*|копиров\w*|резервн\w*','версия':r'верси\w*','раньше':r'стар\w*|вчерашн\w*|предыдущ\w*',
    'возврат':r'возвращ\w*|верну\w*|восстанов\w*|поднять','сбой':r'сбо[яйе]\w*|полом\w*|затер\w*',
    'хранить':r'сохраня\w*|хран\w*','диск':r'диск\w*','экран':r'экран\w*|стол\w*',
    'управлять':r'управл\w*|двигать|нажим\w*|зайти|подключ\w*','мышь':r'мыш\w*|кнопк\w*',
    'удаленно':r'удален\w*|интернет\w*|дома|город\w*','доступ':r'доступ\w*','компьютер':r'компьютер\w*|ноутбук\w*',
    'смотреть':r'видеть|смотр\w*','ремонт':r'ремонт\w*|почин\w*','приобрести':r'купить|покуп\w*|закуп\w*',
    'новый':r'новы\w*','нужен':r'нуж\w*|надо|необходим\w*','предпочтение':r'хот\w*',
    'неопределенно':r'выбрали|выбираем|решаем|уточн\w*','другой':r'друг\w*|чуж\w*',
}
LITERAL=set('не ни без или пока еще и после до теперь вместо между но только куда кому чтобы от'.split())
PATTERNS=[(label,re.compile(pattern)) for label,pattern in VOCAB.items()]
ANCHORS={'office':{'документ','таблица','ячейка','формула'},'security':{'защита','опасный','вложение'},
         'backup':{'копия','возврат','версия','сбой','хранить'},'remote':{'удаленно','экран','управлять','доступ','мышь'}}
def packet(q):
    tokens=[]
    for w in re.findall(r'[а-яёa-z]+',unicodedata.normalize('NFKC',q).casefold().replace('ё','е')):
        t=w if w in LITERAL else next((label for label,rx in PATTERNS if rx.fullmatch(w)),'X')
        if t!='X' or not tokens or tokens[-1]!='X':tokens.append(t)
    if len(tokens)>100 or not tokens:raise ValueError('unsupported question')
    body=json.dumps({'признаки':dict(enumerate(tokens,1))},ensure_ascii=False,separators=(',',':'))
    return body,hashlib.sha256((SYSTEM+'\n'+body).encode()).hexdigest(),tokens

def local_topic(tokens):
    s=set(tokens)
    if 'не' in s or 'ремонт' in s:return 'unclear'
    found=[]
    if s&{'таблица','ячейка'} or ('составлять' in s and 'документ' in s):found.append('office')
    if 'защита' in s or {'опасный','проверять'}<=s:found.append('security')
    if 'копия' in s or ('возврат' in s and s&{'версия','сбой'}):found.append('backup')
    if 'удаленно' in s and s&{'управлять','доступ'}:found.append('remote')
    return found[0] if len(found)==1 else 'unclear'

def validated(raw,tokens):
    try:
        val=json.loads(raw.get('raw',''))
        topic,proof=val['topic'],val['proof']
        if topic=='unclear' and proof==[]:return topic
        if topic not in ANCHORS or not isinstance(proof,list) or not 1<=len(proof)<=4:return None
        if not all(type(i) is int and 0<i<=len(tokens) for i in proof):return None
        if not ANCHORS[topic].intersection(tokens[i-1] for i in proof):return None
        return topic
    except (TypeError,ValueError,KeyError):return None

NEGATED_NEED=re.compile(r'\bне (?:нуж\w*|требу\w*|будем|собираемся)\b|\b(?:ремонт|починить|перчатки|мебель)\b')
INCIDENTAL=re.compile(r'(?:еще |пока )?не зна\w*')
PURPOSE=re.compile(r'\b(?:нуж\w*|надо|хоч\w*|хот\w*|ищ\w*|буд\w*|чтобы|выб\w*|подбира\w*|бер[еу]\w*|что взять|как это|сотрудник\w*|программ\w*|инструмент\w*|долж\w*|боимся|пишем|составл\w*|вернуть|работа\w*)\b')

@lru_cache(maxsize=1)
def saved_topics():
    folder=Path(__file__).resolve().parents[1]/'_данные'/'llm'/'пять-этапов'
    out={}
    for name in ('need-results.json','transfer-results.json','final-blind-results.json'):
        path=folder/name
        if path.is_file():
            for r in json.loads(path.read_text()):
                if r.get('model') in ANCHORS and r.get('key'):
                    out[r['key']]=r['model']
    return out

def route(text,literal=None,*,use_cache=True,proposal=None):
    # Keep past purchases and background separate from the current request.
    current=re.search(r"\b(?:сейчас|теперь)\s+(?:ищу|ищем|выбираю|выбираем|хочу|хотим|нуж\w*)\b",text)
    if current and current.start()>0 and re.search(r"уже (?:есть|куплен\w*|работает)|раньше|прежде",text[:current.start()]):
        return route(text[current.start():],use_cache=use_cache,proposal=proposal)
    if re.search(r"выб\w* между .{1,160}\sи\s",text):
        return 'unclear','comparison',False
    if NEGATED_NEED.search(text):
        return 'unclear','excluded',False
    if literal:
        return literal,'question',False
    # Two independent signals identify a suitable question, never an offer.
    threat=re.search(r"вредонос\w*|шифровальщик\w*|вирус\w*|зараз\w*",text)
    detection=re.search(r"заметить|обнаруж\w*|пресеч\w*|блокир\w*",text)
    screen=re.search(r"рабоч\w+ стол|экран",text)
    distance=re.search(r"из дома|из отпуска|через интернет|из другого (?:офиса|города)",text)
    interact=re.search(r"увид\w*|заход\w*|открывать|перехват\w*|войти",text)
    if bool(threat and detection)!=bool(screen and distance and interact):
        return ('security' if threat and detection else 'remote'),'rules',False
    if not PURPOSE.search(text) or len(text.split())<4:
        return 'unclear','insufficient',False
    try:_,key,tokens=packet(text)
    except ValueError:return 'unclear','insufficient',False
    evidence=set(tokens)
    candidates={t for t,anchors in ANCHORS.items() if anchors & evidence}
    if 'security' in candidates and not evidence&{'опасный','вложение'} and 'антивирус' not in text:
        candidates.remove('security')
    if 'remote' in candidates and not (evidence&{'управлять','смотреть','доступ'} or {'экран','удаленно'}<=evidence):
        candidates.remove('remote')
    if 'backup' in candidates and not evidence&{'возврат','копия'}:candidates.remove('backup')
    if 'office' in candidates and evidence&{'таблица','ячейка','документ'}==set():candidates.remove('office')
    if len(candidates)!=1:
        return 'unclear','insufficient',False
    local=local_topic(packet(INCIDENTAL.sub(' ',text))[2]) if INCIDENTAL.search(text) else local_topic(tokens)
    if local in candidates:return local,'rules',False
    trusted=proposal or (saved_topics().get(key) if use_cache else None)
    if trusted in candidates:return trusted,'model',True
    return 'unclear','undecided',True

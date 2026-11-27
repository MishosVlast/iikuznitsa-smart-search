"""Closed, domain-level concept vocabulary. No SKU, brand or catalog title is exported."""
import re
from collections import defaultdict
from ask52_facts import values,read_cards

# Common operating concepts. The same definitions apply to every buyer and offer.
# label: literal card evidence / observable expressions in ordinary buyer language
TOPIC={
 "grinding":(r"шлифов",r"шлиф|абразив|наждак|чистов.{0,12}обработ"),
 "hole_drilling":(r"сверл",r"сверл|отверсти|дрел"),
 "milling":(r"фрезер",r"фрез"),
 "turning":(r"токар",r"токар|резц"),
 "sharpening_tool":(r"заточ",r"заточ|точить|наточ"),
 "material_science":(r"материаловед",r"материаловед|свойств.{0,28}материал|из чего.{0,24}(?:делают|состо)"),
 "metal_alloys":(r"теори[ия] сплав|легированн|сплавы цветных|железоуглерод",r"сплав|смешивани.{0,15}металл|соедин.{0,10}металл|легир"),
 "heat_treatment":(r"термической|химико-термич",r"нагрев|закал|поверхност.{0,15}сло|химико.термич"),
 "mechanics":(r"техническ.{0,5} механик",r"механик|сил[ыау].{0,18}движени|движени.{0,25}сил"),
 "measurement":(r"техническ.{0,4} измерени|метрологи|приборы измерения",r"измер|метрол|погрешност|точност"),
 "engineering_drawing":(r"график|чтение чертежей",r"черт[её]ж|схем|график"),
 "maintenance":(r"техническое обслуживание|ТОиР|общие сведения по контролю и ремонту",r"обслужи|ремонт|диагност"),
 "reading":(r"литературн.{0,4} чтени|лит iq",r"литератур|чита[ютет]|художественн.{0,10}текст"),
 "mathematics":(r"математик|матемаш",r"математ|арифметик|числ|вычислен"),
 "natural_world":(r"окружающ.{0,5} мир|природных сообществ",r"окружающ|природ|естествознан"),
 "biology":(r"био iq|биологи",r"биолог|жив.{0,10}природ|виды организм"),
 "chemistry_table":(r"таблица менделеева",r"таблиц.{0,15}элемент|химическ.{0,5} элемент|периодическ"),
 "chess":(r"шахмат",r"шахмат|пешк|ходить фигур|клетк.{0,15}фигур"),
 "alphabet":(r"азбуко|звуки и буквы",r"азбук|алфавит|букв"),
 "livestock_yield":(r"продуктивность сельскохозяйственных животных",r"удо[йия]|привес|продуктивност.{0,24}животн"),
 "livestock_breeding":(r"отбор и подбор",r"племен|разведени.{0,10}животн|подбор пар"),
 "fertilizer":(r"удобрени",r"удобрен|подкормк|подкармлив|вносить.{0,16}почву"),
 "soil_management":(r"обработки почвы",r"вспашк|вспах|обработ.{0,6} почв"),
 "gate_drives":(r"промышленными воротами",r"ворот|створк|въезд"),
 "worker_safety":(r"охране труда|вводный инструктаж|общие вопросы от",r"охран.{0,5} труд|безопас.{0,12}рабоч|травматизм|инструктаж"),
 "food_hygiene":(r"личная гигиена",r"гигиен|чистот.{0,12}рук|мыть[её] рук|санитарн.{0,12}одежд"),
 "food_poisoning":(r"пищевые отравления",r"отравлен|отравит"),
 "hot_shrink":(r"термоусаж|термоусад",r"горелк|прогрев|термоусад|нагрева.{0,15}муфт|муфт.{0,15}нагрев"),
 "cold_shrink":(r"холодной усадки",r"без нагрев|без горелк|холодн.{0,12}усад"),
 "pump_repair":(r"ремонт насоса",r"насос|перекачивающ|помп"),
 "industrial_trucks":(r"самосвал",r"самосвал|карьерн.{0,12}грузов|вывоз.{0,12}пород"),
 "mining_drill":(r"буровые станки",r"буров|бурени|скважин"),
 "slurry_thickening":(r"сгустител",r"сгустител|сгущ|осажден|пульп|осадок"),
 "process_control":(r"автоматизация технологических процессов",r"автоматиз|регулирова.{0,15}процесс"),
 "tube_production":(r"процесса трубного",r"прокат.{0,12}труб|трубн.{0,12}прокат|изготовл.{0,12}труб|производств.{0,12}труб"),
 "masonry":(r"стеновой камень",r"кладк|камен.{0,10}стен|кладоч|камн.{0,8}стен|стен.{0,8}кам"),
 "property_testing":(r"средства определения свойств",r"определ.{0,12}свойств|свойств.{0,12}веществ|показател.{0,10}веществ"),
}
# Neutral observations let a model distinguish related concepts, even where a
# lexical match alone does not prove the specific requested topic.
OBS={
 "flat_surface":r"поверхност|плоскост","rotating_disc":r"кругом|круга|вращающ.{0,8}круг",
 "opening_in_material":r"отверсти","tool_on_lathe":r"станок|станке",
 "piece_of_metal":r"заготовк|металл","class_activity":r"ученик|заняти|урок|преподават",
 "forces_and_motion":r"сил[ыау]|движени","object_properties":r"свойств",
 "animal_growth":r"привес|удой|удои|удоев","make_letters":r"букв",
 "analyse_text":r"текст","read":r"чита","heat":r"нагрев|горелк","no_heat":r"без (?:нагрева|горелк)",
 "cable_end":r"кабел|муфт","working_machine":r"механизм|агрегат","lesson_goal":r"разобра|науч|осво",
 "natural_science":r"природ|биологи","board_game":r"фигур|доск","chemical_elements":r"химич|элемент",
 "mine":r"шахт|карьер","shaft":r"скважин","grain_of_ore":r"руд|пород","sediment":r"осад|сгущ",
}
def norm(s):return s.casefold().replace("ё","е")
def concept_labels(text,side):
    text=norm(text)
    return {k for k,patterns in TOPIC.items() if re.search(patterns[side],text)}
def option_groups(cards,groups,axis):
    out=defaultdict(lambda:defaultdict(list))
    for i,g in enumerate(groups):
        for sku in g:
            if sku not in cards:continue
            for val in values(cards[sku],axis):
                for code in concept_labels(val,0):
                    if sku not in out[code][i]:out[code][i].append(sku)
    return {code:list(x.values()) for code,x in out.items() if len(x)<len(groups)}
def payload(db,groups,axis,text):
    if axis not in ("course","topic","purpose") or not text:return None,{}
    t=norm(text)
    if re.search(r"не (?:знаю|помню|уверен)|\bили\b|\bлибо\b",t):return None,{}
    cards=read_cards(db,groups)
    options=option_groups(cards,groups,axis)
    cues=sorted(concept_labels(text,1));obs=sorted(k for k,v in OBS.items() if re.search(v,t))
    if not options or not (cues or obs):return None,{}
    return dict(cues=cues,observations=obs,options=sorted(options)),options

def enroll_decision(options,code,groups):
    result=options.get(code)
    if not result:return "unknown",groups
    return ("selected" if len(result)==1 else "narrowed"),result

# Display labels describe one facet and can point to several families.
LABELS=dict(grinding="Шлифование",hole_drilling="Сверление",milling="Фрезерование",
    turning="Токарная обработка",sharpening_tool="Заточка инструмента",
    material_science="Материаловедение",metal_alloys="Сплавы",heat_treatment="Термическая обработка",
    mechanics="Техническая механика",measurement="Измерения",engineering_drawing="Чертежи",
    maintenance="Обслуживание и ремонт",reading="Литературное чтение",mathematics="Математика",
    natural_world="Окружающий мир",biology="Биология",chemistry_table="Таблица химических элементов",
    chess="Шахматы",alphabet="Азбука",livestock_yield="Продуктивность животных",livestock_breeding="Подбор животных",
    fertilizer="Удобрения",soil_management="Обработка почвы",gate_drives="Промышленные ворота",
    worker_safety="Охрана труда",food_hygiene="Личная гигиена",food_poisoning="Пищевые отравления",
    hot_shrink="Термоусадка",cold_shrink="Холодная усадка",pump_repair="Ремонт насоса",
    industrial_trucks="Самосвалы",mining_drill="Буровые станки",slurry_thickening="Сгустители",
    process_control="Автоматизация процессов",tube_production="Производство труб",masonry="Стеновой камень",
    property_testing="Определение свойств")

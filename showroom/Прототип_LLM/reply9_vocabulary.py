"""Approved generic concepts. Raw card text, vendor names, offer IDs and values stay local."""
import re
from collections import defaultdict
from ask52_facts import values,QUESTIONS
from ask52_match import typed
from ask52_concepts import TOPIC,OBS,norm

valid_axis=set(QUESTIONS)
# A concept must be an explicit catalog subject, not an inferred product benefit.
BUYER_TOPICS={k:v[1] for k,v in TOPIC.items()}
# Reading and counting are different requests ("читают" versus "считают").
BUYER_TOPICS["reading"]=r"литератур|\bчит(?:аю|ае|ал|ат|ающ)|художественн.{0,10}текст"
SUBJECTS={k:v[0] for k,v in TOPIC.items()}
SUBJECTS.update({
    "electrical_engineering_basics":r"основы электротехники",
    "flow_metering":r"измерения расхода",
    "pressure_regulation":r"регуляторы давления",
    "hydraulic_equipment":r"гидроаппарат",
    "hydraulic_pumps":r"гидравлические насосы",
    "pump_diagnosis":r"диагностика гидравлических насосов",
    "hydraulic_motors":r"гидродвигател",
    "drawing_metal_wire":r"волочение",
    "basic_alloy_theory":r"теории сплавов",
    "alloyed_steel":r"легированные стали",
    "nonferrous_alloys":r"сплавы цветных металлов",
    "iron_carbon_alloys":r"железоуглеродист",
    "metal_crystallization":r"кристаллизац",
    "testing_metal_materials":r"испытаний металлов",
    "full_curriculum_bundle":r"весь комплект|8 разделов",
    "occupational_safety_intro":r"вводный инструктаж",
    "occupational_safety_management":r"суот",
    "first_aid":r"первая помощь|первой помощи",
    "office_first_aid":r"первая помощь в офисе",
    "fire_prevention":r"пожарная безопасность",
    "electrical_safety":r"электробезопасност",
    "personal_hygiene":r"личная гигиена",
    "disinfection":r"дезинфекц",
    "paper_crafts":r"работа с бумагой",
    "grammar_spelling":r"орфографи",
    "word_structure":r"состав слова",
    "sentence_structure":r"синтаксис",
    "letters_and_sounds":r"звуки и буквы",
    "russian_language":r"русский язык|рус iq",
    "continents_and_oceans":r"материков и океанов",
    "national_geography":r"география россии",
    "astronomy":r"астро iq|астроном",
    "physical_science":r"физ iq|физик",
    "language_for_nonnative_learners":r"инофон",
    "magnetic_separation":r"магнитные сепараторы",
    "jaw_crushing":r"щековые дробилки",
    "cone_crushing":r"конусные дробилки",
    "screening_ore_by_size":r"грохот",
    "mining_rail_cars":r"вагонетки",
    "bearings":r"подшипник",
    "gear_reducers":r"редуктор",
    "lubricants":r"смазочн",
    "pipe_repair":r"ремонт трубопровод",
    "bolted_joint_repair":r"ремонт разъемных соединений",
    "permanent_joint_repair":r"ремонт неразъемных соединений",
    "wall_stone":r"стеновой камень",
    "brick_and_stone":r"кирпич и камень",
    "livestock_feed":r"питательность кормов",
    "weed_management":r"сорные растения",
    "electrical_line_supports":r"опор(?:ы|а)? лэп",
    "ecosystem_construction":r"конструктор природных сообществ",
    "cold_stamping":r"холодная штамповка",
})
PURPOSE={
 "digital_exhibition":r"виртуальн\w* (?:школьн\w* )?музей|виртуальн\w* выставк",
 "satellite_vehicle_tracking":r"спутникового мониторинга|глонасс/gps",
 "freight_forwarding":r"экспедирование",
 "transport_operations":r"управление автотранспортом",
 "transport_management_system":r"управление перевозками",
 "support_included":r"\bwith support\b|\bincluding support\b",
 "support_excluded":r"\bwith no support\b|\bwithout support\b",
 "mail_connector":r"connector for outlook",
 "mail_antivirus":r"mdaemon antivirus",
 "file_transfer_server":r"turboftp server",
 "file_transfer_sdk":r"turboftp sdk",
 "cad_drawing_viewer":r"cadviewer",
 "drawing_format_converter":r"autoxchange",
 "merge_drawing_files":r"dwgmerge",
 "inventory_agent":r"агент инвентаризации",
}
ROLES={"renew_existing_right":r"продлени|\brenewal\b","transition_from_existing_edition":r"лицензи[яи] перехода|cross.grade|обновление лицензии",
 "additional_capacity_for_existing_right":r"на дополнительный ip|дополнительного ip",
 "full_version_item":r"полная версия|^full$|новая лицензия|лицензия базовая","rental_item":r"аренд"}
EDITIONS={"individual_edition":r"\bsingle\b","team_edition":r"\bteam\b","professional_edition":r"\bпроф\b|\bprofessional\b",
 "standard_edition":r"стандарт|\bstandard\b","corporate_edition":r"\bкорп\b|enterprise",
 "full_server_edition":r"\bfull server\b","client_front_end":r"front.?end","floating_right":r"(?<!non-)\bfloating license\b",
 "standalone_install":r"\bstandalone\b","render_only":r"render.only","gui_edition":r"\bgui\b","basic_edition":r"базовая версия"}
FORMATS={"physical_medium":r"носител|физическ|\bdvd\b","boxed_delivery":r"коробоч","electronic_delivery":r"электрон",
 "network_delivery":r"сетевая версия","learning_management_delivery":r"\bсдо\b","tests_only":r"\bтесты\b"}
MEASURES={"months":"requested_licence_duration","grade":"requested_school_grade","users":"requested_users",
 "workstations":"requested_workstations","cpu":"requested_processors","ip":"requested_addresses","pc":"requested_computers"}
TAGS=set(SUBJECTS)|set(PURPOSE)|set(ROLES)|set(EDITIONS)|set(FORMATS)|set(MEASURES.values())|{"quoted_subject","stated_model_identifier"}

# Encode observations, rather than sending the private sentence or catalog text.
# Ordered observations retain correction/uncertainty and the unit of a count.
OBSERVATIONS={**OBS,**BUYER_TOPICS,
 "electric_current":r"ток(?:а|ом|у)?\b|напряжени|электрическ.{0,9}цеп",
 "circuit_diagram":r"цеп[иеяь]|электротехн","metal_combination":r"соедин.{0,16}металл|смеши.{0,12}металл",
 "wire_through_die":r"проволок|волочени|волок[уе]","fluid_pressure":r"давлени|гидравли|жидкост",
 "drawing":r"черт[её]ж","paper":r"бумаг","fold_and_cut":r"склад[ыьи]|выреза|поделк",
 "earth_and_people":r"населени|материк|океан","nation":r"стран[аыеу]|росси",
 "hazard_at_work":r"охран.{0,8}труд|травм|безопасност","working_place":r"рабоч.{0,6}мест|производств",
 "rescue_injured":r"пострадавш|ранени|кровотеч|помощ","fire":r"возгора|огнетуш|пожар",
 "liquid_flow":r"расход.{0,12}(?:веществ|жидк)|поток",
 "rotating_workpiece":r"враща.{0,12}заготов|заготов.{0,18}враща|резец|стружк",
 "brick":r"кирпич","wall":r"стенов|кладк","sieve_material":r"просеи|решет|размер.{0,8}куск",
 "star_system":r"планет|звезд|небесн","spelling":r"правописан|ошибк.{0,8}слов",
 "part_of_word":r"приставк|суффикс|корень слова","feed_animals":r"корм|рацион","tracks_vehicles":r"спутник|координат|местоположен|диспетч",
 "incoming_mail":r"письм|почтов|почт[ауе]","link_to_app":r"соединить|связать|синхрониз|подключить",
 "new_acquisition":r"с нуля|впервые|первичн|новая|никогда не покуп",
 "existing_agreement":r"имеющ|предыдущ|уже (?:есть|куп|польз)|действующ",
 "later_expiry":r"продл|еще.{0,12}срок|истек|заканчива",
 "higher_tier":r"старш.{0,8}редакц|повысить|повышен|старш.{0,8}верс|перейти|переход",
 "add_one_address":r"дополнительн.{0,12}адрес|добав.{0,20}(?:ip|адрес)",
 "one_developer":r"один.{0,9}(?:разработ|программист)|индивидуаль|на одного",
 "several_developers":r"команд|коллектив|нескольк.{0,12}(?:разработ|программист)",
 "rented":r"аренд","support_engineers":r"поддержк|сопровожд|инженер",
 "needs_physical_copy":r"диск|носител|физическ","download":r"скача|электронн|по сети",
 "no_knowledge":r"не знаю|не помню|не уточнил|неизвестн|не уверен|не скажу",
 "alternative":r"\bили\b|\bлибо\b","negation":r"\bне\b|\bбез\b","contrast":r"\bно\b|\bа\b",
 "must_also":r"обязательн|одновременно|вместе|заодно|плюс","cost_requirement":r"рубл|цен[ауы]|бюджет",
 "platform_requirement":r"совместим|платформ|\blinux\b|windows|macos",
 "unsupported_unit":r"учебн.{0,8}час|академическ.{0,8}час",
}
# Atomic details describe the scene without naming an offer. Word boundaries
# prevent workplace safety ("труд") becoming a reference to ore ("руда").
OBSERVATIONS.update({
    "feed_animals":r"\bкорм\w*|\bрацион(?:а|е|у|ом|ы)?\b",
    "read":r"\bчит(?:аю|ае|ал|ат|ающ)",
    "grain_of_ore":r"\bруд(?:а|ы|у|е|ой|н\w*)\b|\bпород\w*",
    "support_engineers":r"техподдерж|техническ\w* поддержк|техническ\w* сопровожден|служб\w* поддержк",
    "medical_emergency":r"скора[яю]|скорую|кровотеч|реанимац|до приезда (?:медик|врач)",
    "office_environment":r"офис|кабинетн\w* сотрудник",
    "celestial_orbit":r"орбит|созвезди|небосвод|небесн",
    "crop_field":r"всход|посев|культурн\w* растен|на (?:наших )?полях",
    "unwanted_plant":r"сорняк|бурьян|нежелательн\w* растен",
    "goods_in_transit":r"груз|доставк\w* товар",
    "third_party_shipment":r"экспедитор|чуж\w* груз|товар\w* клиент",
    "digital_collection":r"экспонат|экспозиц|экскурс",
    "online_visit":r"в интернет|виртуальн|дистанционн",
    "conical_parts":r"конус","opposed_jaws":r"щеков","rock_size_reduction":r"дроблен|измельч",
    "writing_correctly":r"без ошиб|правописан|диктант",
    "material_steel":r"\bстал[ьи]|сталь","alloying_element":r"хром|никел|легирующ",
    "previous_grade":r"окончил|закончил|прошл\w* класс",
    "geographic_map":r"географ|картограф|на карте","world_landmass":r"континент|материк|океан",
    "atmosphere_weather":r"погод|осадк|атмосфер","measure_speed":r"скорост|расстоян",
    "flat_abrasive":r"шероховат|абразив|наждач","sharp_edge":r"режущ\w* кромк|острот|тупит",
    "computer_drawing":r"чертеж|чертить|эскиз","rotate_cutting_tool":r"вращающ\w* инструмент|фрез",
    "sample_under_force":r"растяжен|изгиб|ударн\w* нагрузк|испыта\w* прочност",
    "fluid_machine":r"насос|перекач|качает|гидравлич","move_liquid":r"подать жидкост|перекача",
    "transport_route":r"маршрут|рейс|перевозк","fleet_manager":r"автопарк|диспетчер",
    "inventory":r"инвентар|опись|учет оборудован","document_view":r"просмотр|открыть файл",
    "convert_formats":r"конверт|преобразова\w* формат","merge_documents":r"объедин\w* файл|слить файл",
    "store_file":r"хранить файл|файлов\w* сервер","exchange_files":r"переда\w* файл|файлообмен",
    "recipe_hygiene":r"мыть руки|мыли руки|мытье рук|чистот\w* рук",
    "equipment_failure":r"поломк|неисправност|отказ механизм","repair_operation":r"ремонт|почин|замен\w* деталь",
    "iron_component":r"\bжелез","carbon_component":r"углерод|чугун","alloy_mixture":r"сплав|смесь металл",
    "computer_user":r"пользовател|учетн\w* запис","physical_workplace":r"рабоч\w* мест",
    "structural_word":r"суффикс|приставк|окончани\w* слов","language_learner":r"иностран\w* учен|неродн\w* язык",
    "stitch_or_fold":r"согнут|сгиба|складыва|аппликац","crop_nutrition":r"питани\w* растен|удобрен|подкормк",
    "wild_plants":r"нежелательн\w* сосед|дикорастущ","electrical_circuit":r"замкнут\w* цеп|сила тока|напряжени",
    "factory_worker":r"рабоч\w* мест|производственн|на заводе","injury_prevention":r"предотвра\w* травм|предупре\w* травм",
    "liquid_in_pipe":r"труб\w*|трубопровод",
    "fluid_quantity":r"сколько жидкост|объем жидкост|прошл\w* жидкост",
    "rate_over_time":r"за (?:минуту|секунду|час)|в единицу времени",
    "physical_instrument":r"прибор|датчик|расходомер",
    "sorting_by_size":r"крупн\w* кус|отделя\w* крупн|сорти\w* по (?:размер|крупност)",
    "screen_or_sieve":r"\bсит(?:ом|а|о|е)\b|решет|просеива",
    "vibrating_machine":r"вибрац|вибрир|трясется",
    "metal_specimen":r"металлическ\w* образ|образц\w* металл",
    "mechanical_test":r"испыт|исследу\w* результат",
    "transmission_wire":r"провод\w* воздушн|электропередач|воздушн\w* лини",
    "load_bearing_support":r"\bстойк|держатс|опорн\w* конструкц",
    "biological_community":r"лесн\w* сообществ|экосистем|растен\w* и животн",
    "interactions_in_nature":r"пищев\w* цеп|связаны между собой|взаимодейств\w* вид",
    "build_simulation":r"собра\w* на экране|моделир|состав\w* на компьютере",
    "mail_filter":r"спам|нежелательн\w* письм|фильтр\w* почт",
    "prevent_electric_injury":r"поражени\w* током|удар\w* током",
    "current_grade":r"поступил|перешл|переведен",
    "initial_purchase":r"первоначальн|впервые|первая покупка",
    "additional_period":r"еще один период|следующ\w* срок",
})
SIGNALS=set(OBSERVATIONS)|set(MEASURES.values())|{"missing_detail","named_identifier","quoted_words"}

def signal_codes(text,axis):
    s=norm(text)
    hits=sorted((m.start(),key) for key,pat in OBSERVATIONS.items() for m in re.finditer(pat,s))
    labels=[]
    for _,key in hits:
        if not labels or labels[-1]!=key:labels.append(key)
    for kind,_ in (typed(s,axis) if axis in ("level","term","quantity") else []):
        if kind in MEASURES:labels.append(MEASURES[kind])
    return labels[:70]

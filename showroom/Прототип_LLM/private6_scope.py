"""Keep the object and operation in separate clauses from exclusions and history."""
import re
from dataclasses import dataclass
from private6_reference import selected_reference
from ask52_concepts import norm
from reply9_context_vocab import clauses as previous_clauses,MARKERS,CODES
from reply9_vocabulary import SIGNALS

# These are observations, not catalog claims. Both decision policies see them.
ATOMS={
 "compress_gas":r"компрессор|сжа(?:ть|ты[ймх]|того) воздух|нагнет\w* (?:сжат\w* )?воздух",
 "pneumatic_network":r"пневмат|воздушн\w* магистрал",
 "external_body_shape":r"экстерьер|телосложен|пропорци\w* (?:тела|туловищ)|постановк\w* ног",
 "farm_animal":r"коров|бык|скот|лошад|коз[аыу]",
 "cooling_melt":r"расплав|жидк\w* металл|застыва|остыва",
 "crystal_growth":r"кристалл|затвердев|отвердев",
 "oil_circulation":r"куда.{0,22}масл|пода[её]тся масл|подач\w* масл|масляный канал|циркуляц\w* масл",
 "friction_contact":r"трущ|трени[ея]|износ",
 "machine_oil":r"смазк|смазыва|масл[аоу]",
 "machine_pump":r"насос|помп","fault_search":r"диагност|искать причину|находить причин|найти причин|неисправн|выяснить.{0,13}почему",
 "pressure_loss":r"потерял.{0,8}давлен|упало давление|не держит давлен|упал напор",
 "receive_remote_files":r"(?:принима|приним|получа)\w* файл|загружать к нам|файлы партнер",
 "self_host":r"на нашей машине|собственн\w* сервер|на своем сервере|разверн\w* сервер|разворач\w* сервер",
 "client_application":r"клиентск\w* (?:програм|прилож)|на стороне клиента",
 "center_drill":r"сверл|отверсти","surface_finish":r"шлиф|абразив|шероховат",
 "rotate_spindle":r"шпиндел|резец|вращающ\w* заготов",
 "writing_system":r"орфограф|грамотн\w* пис|грамматик","word_parts":r"морфем|суффикс|окончани\w* слов|приставк",
 "operating_device":r"устройств|механизм|агрегат","protect_electrical_circuit":r"замыкан|перегрузк",
 "cooling_or_heating":r"охлажден|термообраб|закалив","fasten_joint":r"крепеж|скрепить|соединен",
 "prevent_injury":r"пострадав|первая помощ|травм","learning_all_subjects":r"все разделы|все темы|целый комплект|курс целиком",
}
ATOMS.update({
 "introductory_overview":r"вводн|общ(?:ий|ие|их) (?:курс|основ|принцип)|в целом|основы технологии",
 "single_specialization":r"отдельн\w* операци|конкретн\w* операци|узк\w* тем|специализаци",
 "reference_standard":r"эталон|метрологи|погрешност","number_arithmetic":r"прибав|сложени|вычесть|вычитан|перейти через десяток",
 "remove_microbes":r"обеззаражив|дезинфекц","remove_insects":r"дезинсекц|борьб\w* с насеком",
 "chemical_reactions":r"реакци\w*|школьн\w* хими|курс химии","life_safety_subject":r"безопасност\w* жизнедеятельност|\bобж\b",
 "technology_subject":r"предмет.{0,20}технологи|жизнедеятельност\w* и технологи",
 "multiple_documents":r"отдельн\w* чертеж|нескольк\w* чертеж|дв[ау] чертеж|разн\w* подразделени",
 "combine_into_one":r"объедин|слиян|слить|один общий файл","client_outbound":r"клиент для (?:отправки|передачи|приема) файл|подключиться к удаленн|на сервер партнер|к удаленному хранилищу",
 "mail_filter_gateway":r"шлюз|фильтрующ\w* узел","incoming_mail":r"почтов|письм|сообщени",
 "emergency_evacuation":r"эвакуаци|пожарн\w* сигнализац","fire_event":r"пожар|возгоран",
 "metalworking_fundamentals":r"металлообработ|технологи\w* обработки металл",
})
ATOMS.update({
 "removing_moisture":r"сушк|высуш|убрать влагу","mineral_feed":r"рудн\w* продукт|обогащен\w* руд|руд.{0,9}сырье",
 "underground_track":r"подземн\w* дорог|в шахте|под землей","electric_traction":r"тягов\w* машин|электровоз|тягой",
 "brightness_between_frames":r"скачет яркост|яркост.{0,16}кадр|таймлапс","suppress_flicker":r"убрать.{0,12}мерцан|подавить мерцан|без мерцания",
 "pressure_vessel":r"котел|котл[а-я]|сосуд под давлением","industrial_sanitation":r"санитарн\w* услов",
 "normal_pump_design":r"нормальн\w* работ\w* гидронасос|устройств\w* гидронасос",
 "maintain_setpoint":r"удержива\w* заданн|поддержива\w* заданн|регулятор",
 "remove_liquid_vacuum":r"вакуумн\w* фильтр|отделени\w* жидкост",
 "insulated_conductors":r"жилы и оболочки|кабельн\w* издел|тип\w* кабел",
 "mailboxes":r"ящик\w* сотрудник|ящик\w* пользовател",
 "permanent_joint":r"неразъемн|сварн\w* стык|без разрушения",
 "current_goal":r"именно|интересует|требуется|ищем|нуж(?:ен|но|на|ны)","prior_possession":r"уже (?:есть|купил|имеет|зна|проход)|уже устроил",
 "correction":r"точнее|вернее|поправлюсь|передумал|вместо|оговорил",
 "positive_example":r"например|скажем|к примеру","comparison_only":r"для сравнения|в качестве примера",
 "necessary_together":r"сразу оба|совместн|оба раздела|в одном курсе",
})
EXTRA_SIGNALS=set(ATOMS)
STOP=re.compile(r"не (?:знаю|уверен|выбра|решил|согласова|помню|могу (?:объяснить|сказать|назвать))|неизвестн|"
                r"не определ|не выясн|пока (?:спорят|выбираем)|то ли|выбрать.{0,12}завтра|не записали|не подтверд.{0,14}за какую|не прислал|не утверд|спор.{0,14}не решил|выберем потом|еще не успели|выяснится после|тема не вписана|пока обсуждаем|еще не говорил|что именно.{0,25}не|без разницы|\b(?:возможно)\b|"
                r"если|при условии|подтвержденн.{0,15}(?:доступ|право)|только при|нет (?:сведений|подтверждения)|"
                r"бюджет|совместим|платформ|лицензи|одновременн.{0,12}доступ|безопасн.{0,12}внедр|"
                r"\d|[₽$€]|\b(?:рубл\w*|android|windows|linux|macos)\b")
BACKGROUND=re.compile(r"уже (?:прош|проход|разбира|изуч|осво)|предыдущ.{0,12}(?:урок|раз)|в прошл.{0,8}(?:раз|месяц|году)|"
                      r"в .{0,10}черновике|на полях|для прошлой работ|в прошлый раз|только фон|для сравнения|на другом участке|соседняя группа|уже (?:умеем|умели|изучили|заказаны|работает)|уже устроил|на экскурсии видели|как (?:наглядное пособие|пример)|для примера|первая мысль была|в прошлой мастерской|ведет друг|другой преподаватель|в другие дни|отдельным блоком|по другой программ|уже (?:долго |давно )?(?:знают|есть|имеется|устроил)|пособие уже есть|уже (?:купили|нашли)|потом перейд|будет потом|уже прошли|еще не выбирали (?:станок|редакцию)|раньше (?:учили|обсуж|проход)")
EXCLUDED=re.compile(r"не (?:подход|будут|покупаем|нуж|вход|просил|планир|интерес|относит|рассматри|покупа|связан|включа|понадоб|берем|требу)|"
                    r"не (?:будем|хотим) (?:брать|изучать|разбира|покупать)|"
                    r"пока рано|отношения не имеет|на следующий семестр|недостаточно|нам мало|слишком узк|не берем|исключаем|пропустят|не входит|оставим (?:на потом|за рамками)")
UNSUPPORTED_NEG=re.compile(r"\b(?:не|без)\b")
SKIP_WORDS=re.compile(r"^(?:вот (?:это|этого)|это и есть|таков[ао]|об этом|такой|спасибо|больше пожеланий нет)")
SPLIT=re.compile(r"[.!?;]+|,\s*(?=затем на полях)|,\s*(?=[^,.!?]{2,60}только фон)|,\s+(?:а|но|зато)\s+(?=не\s)|,\s+(?:а|но|зато)\s+|,\s*(?=без специализаци)|,\s*(?=[а-я]+(?:\s+[а-я]+){0,5}\s+(?:не (?:просил|нуж|вход|связан)|уже (?:прош|изуч)))")
@dataclass(frozen=True)
class Clause:
    role:str
    text:str
    atoms:tuple

def analyze(text,axis,resolve_references=True):
    raw=norm(text)
    # A reference to "the first one" cannot waive an accompanying commercial
    # or platform requirement. Check the full unshortened sentence first.
    if re.search(r"\d|[₽$€]|рубл|стоимост|бюджет|договор|лицензи|совместим|платформ|\b(?:windows|linux|macos|android|ios)\b|только если|при условии|обязателен доступ",raw):
        return [],"unknown_or_external_constraint"
    reference=selected_reference(text) if resolve_references else None
    if reference:
        selected,others,_=reference
        focus,issue=analyze(selected,axis,False)
        if issue:return [],issue
        for other in others:
            rest,_=analyze(other,axis,False)
            focus.extend(Clause("background",c.text,c.atoms) for c in rest)
        return focus,None
    if resolve_references and not reference and re.search(r"мне поручили|отвеча(?:ет|ю) (?:я|наставник)|вопрос взял (?:я|сосед)",raw):return [],"unresolved_reference"
    if re.search(r"обязательн\w* и .+, и |сразу об[ае] (?:раздел|тем|возможност)|одновременн\w* (?:умет|поддерж|доступ)|гаранти|кто именно|пока не утвержд|решим позже",raw):return [],"unverified_joint_requirement"
    if STOP.search(raw):return [],"unknown_or_external_constraint"
    result=[]
    for phrase in SPLIT.split(raw):
        phrase=phrase.strip(" ,")
        # These idioms state a positive unmet need or a physical property.
        phrase=re.sub(r"не хватает (?:именно )?", "требуется ",phrase)
        phrase=re.sub(r"без разрушения разделить на части нельзя","неразъемное соединение",phrase)
        if not phrase:continue
        if re.search(r"ученикам нужен урок из утвержденного плана|чем занимались в прошлый раз|сегодня работаем по основной строке|пометка на полях от другой группы",phrase):continue
        background=BACKGROUND.search(phrase);exclusion=EXCLUDED.search(phrase)
        if exclusion or re.match(r"не (?:насос|привод|сам|клиент|сервер|переход|техник|курс|отдельн)",phrase) or re.search(r"без специализации на",phrase):role="excluded"
        elif background:role="background"
        else:role="need"
        if re.search(r"об[ае] (?:раздела|задачи|условия).{0,30}(?:одном|одной|совместно)|сразу.{0,15}(?:в одном|вместе)",phrase):
            return [],"unverified_joint_requirement"
        if role=="need" and re.search(r"(?<!\w)(?:или|либо)(?!\w)",phrase):return [],"undecided_alternatives"
        if role=="need" and UNSUPPORTED_NEG.search(phrase) and not re.search(r"без (?:нагрева|ошибок|горелки)",phrase):
            return [],"unscoped_negation"
        if role=="need" and SKIP_WORDS.search(phrase) and len(phrase.split())<8:continue
        old=previous_clauses(phrase,axis)
        cues=list(dict.fromkeys([a for a in old if a not in MARKERS]+[k for k,p in ATOMS.items() if re.search(p,phrase)]))
        # Neither "расплав" nor "отрасль" proves a different metallurgical subject.
        if "расплав" in phrase and not re.search(r"\bсплав",phrase):
            cues=[k for k in cues if k not in ("metal_alloys","alloy_mixture")]
        result.append(Clause(role,phrase,tuple(cues)))
    if len(result)>6:return [],"too_many_clauses"
    if not any(c.role=="need" for c in result):return [],"no_positive_need"
    return result,None

ALL_ATOMS=SIGNALS|CODES|EXTRA_SIGNALS
# Exact, directly usable combinations belong in the strong rules comparator.
PAIRS={
 "hydraulic_pumps":({"normal_pump_design"},),
 "pressure_regulation":({"maintain_setpoint","fluid_pressure"},),
 "vacuum_filtration":({"remove_liquid_vacuum"},),
 "permanent_joint_repair":({"permanent_joint","repair_operation"},),
 "cable_types":({"insulated_conductors"},),
 "mail_server":({"mailboxes","incoming_mail"},),
 "mathematics":({"number_arithmetic"},),
 "pipe_repair":({"repair_operation","liquid_in_pipe"},),
 "metrology_foundations":({"reference_standard","measurement"},),
 "school_chemistry":({"chemical_reactions"},),
 "school_life_safety_technology":({"life_safety_subject","technology_subject"},),
 "disinfection":({"remove_microbes","remove_insects"},),
 "merge_drawing_files":({"multiple_documents","combine_into_one"},),
 "email_gateway":({"mail_filter_gateway","incoming_mail"},),
 "fire_prevention":({"fire_event","emergency_evacuation"},),
 "general_metalworking":({"metalworking_fundamentals","introductory_overview"},),
 "air_compression":({"compress_gas"},),
 "animal_conformation":({"external_body_shape","farm_animal"},),
 "metal_crystallization":({"cooling_melt","crystal_growth"},),
 "geography":({"geographic_map","world_landmass"},),
 "ore_drying":({"removing_moisture","mineral_feed"},),
 "mine_electric_traction":({"underground_track","electric_traction"},),
 "video_deflicker":({"brightness_between_frames","suppress_flicker"},),
 "machine_lubrication_system":({"machine_oil","oil_circulation"},),
 "lubricants":({"machine_oil","friction_contact"},),
 "file_transfer_server":({"receive_remote_files","self_host"},),
 "pump_diagnosis":({"machine_pump","fault_search"},),
}
def explicit(clauses):
    facts={k for c in clauses if c.role=="need" for k in c.atoms}
    return sorted(k for k,rules in PAIRS.items() if any(r<=facts for r in rules))

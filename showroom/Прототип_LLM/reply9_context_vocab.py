"""Closed vocabulary of observable properties and clause roles. No original tokens are sent."""
import re
from reply9_vocabulary import signal_codes
from ask52_concepts import norm

OBS={
 "feed_for_farm_animals":r"корм|рацион.{0,12}(?:скот|животн)",
 "nutritional_value":r"питательн|калорий|питани\w* животн",
 "soil_or_seedbed":r"почв|вспаш|рыхлен|посев|пашн",
 "turn_or_loosen_soil":r"пахать|вспаш|рыхл|вскапыва",
 "diameter_or_dimension":r"диаметр|длин[ау] детали|размер детали",
 "precision_instrument":r"микрометр|штангенциркул|калибр|измерительн\w* инструмент",
 "magnetic_field":r"магнит|намагнич","magnetic_particles":r"железосодержащ|частиц\w* железа",
 "separate_material":r"вытягива|извлеч|выдел\w* из|отдел",
 "fiction_plot":r"сюжет|персонаж|герой|героев","fiction_author":r"художественн\w* произведен|автор.{0,14}(?:выстроил|пишет|опис)",
 "detachable_connection":r"разобрать|разбирать.{0,9}стык|разборн","bolts_or_nuts":r"болт|гайк",
 "plastic_material":r"пластик|полимер","material_composition":r"из каких|из чего",
 "embed_capability":r"встроить|интегрир|добавить в сво","develop_software":r"пишем программу|разработчик|разрабатываем",
 "file_transmission":r"пересылк.{0,12}файл|передач.{0,12}файл",
 "document_typography":r"верстать|сверстать|абзац|заголовк","electrical_switching":r"контактор|замыка.{0,12}цеп",
 "presentation_surface":r"электронн\w* доск|классн\w* доск|писать поверх",
 "reduce_particle_size":r"измельч|раздроб|мелк\w* кус|разделить на кус",
 "rotation":r"враща|обороты","horizontal_plane":r"плоскост|горизонтальн",
 "air_temperature":r"температур|охлажд|термометр","electrical_voltage":r"напряжени|вольт",
 "study_human_language":r"словарн|произношени|говорить на|изучать язык",
 "app_installation":r"установить программ|развернуть прилож",
 "visit_remotely":r"из дома|дистанционно|онлайн","school_subject":r"предмет|ученик|учебн",
}
MARKERS={"buyer_describes_need","buyer_describes_background","buyer_excludes_this","clause_end"}
CODES=set(OBS)|MARKERS

def clauses(text,axis):
    s=norm(text)
    out=[]
    for part in re.split(r"[.!?;]+|,\s*но\s+",s):
        if not part.strip():continue
        marked=sorted((m.start(),key) for key,pat in OBS.items() for m in re.finditer(pat,part))
        tokens=signal_codes(part,axis)+[key for _,key in marked]
        if not tokens:continue
        if re.search(r"ведет друг|ведёт друг|другой преподаватель|уже (?:про[шх]|разбирали|изучали)|в прошлом.{0,8}(?:месяце|году)",part):
            role="buyer_describes_background"
        elif re.search(r"не (?:будем|нужен|нужна|нужно|связан)|пропустят|исключаем",part):
            role="buyer_excludes_this"
        else:role="buyer_describes_need"
        out.extend([role,*dict.fromkeys(tokens),"clause_end"])
    # Truncating the end of a buyer turn can remove an obligation.
    return out if len(out)<=70 else []

def local_composition(tags):
    pairs={
      "livestock_feed":{"feed_for_farm_animals","nutritional_value"},
      "soil_management":{"soil_or_seedbed","turn_or_loosen_soil"},
      "reading":{"fiction_plot","fiction_author"},
      "measurement":{"precision_instrument","diameter_or_dimension"},
      "magnetic_separation":{"separate_material","magnetic_field","magnetic_particles"},
      "file_transfer_sdk":{"develop_software","file_transmission","embed_capability"},
      "bolted_joint_repair":{"bolts_or_nuts","detachable_connection"},
    }
    demand=set();included=False
    for t in tags:
        if t in MARKERS:included=t=="buyer_describes_need"
        elif included:demand.add(t)
    return [k for k,v in pairs.items() if v<=demand]

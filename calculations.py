from sqlalchemy.orm import joinedload

from database import AssemblyType, BOMItem


def part_demand(session, part):
    """Полная потребность в детали по плану всех сборок."""
    rows = session.query(BOMItem).filter_by(part_id=part.id).all()
    return sum(r.qty_per_assembly * r.assembly.planned_qty for r in rows)


def part_demand_remaining(session, part):
    """Потребность только на ещё не собранные сборки."""
    rows = session.query(BOMItem).filter_by(part_id=part.id).all()
    return sum(r.qty_per_assembly * r.assembly.remaining for r in rows)


def part_to_make(session, part):
    """Сколько деталей ещё осталось изготовить."""
    return max(0, part_demand_remaining(session, part) - part.made_qty)


def part_in_assembled(session, part):
    """Сколько деталей ушло в уже собранные (отправленные) сборки."""
    rows = session.query(BOMItem).filter_by(part_id=part.id).all()
    return sum(r.qty_per_assembly * r.assembly.assembled_qty for r in rows)


def part_total_made(session, part):
    """Всего изготовлено: на складе + израсходовано в собранных сборках."""
    return part.made_qty + part_in_assembled(session, part)


def completion_percent(done, total):
    """Процент выполнения от 0 до 100; нулевой план считается выполненным."""
    if total <= 0:
        return 100
    return max(0, min(100, round(done * 100 / total)))


def parts_stats(session, parts):
    """Все показатели деталей одним запросом: составы со сборками
    загружаются сразу для всего списка. Возвращает {part_id: {...}}."""
    if not parts:
        return {}
    items = (session.query(BOMItem)
             .filter(BOMItem.part_id.in_(p.id for p in parts))
             .options(joinedload(BOMItem.assembly))
             .all())
    by_part = {}
    for it in items:
        by_part.setdefault(it.part_id, []).append(it)
    stats = {}
    for p in parts:
        rows = by_part.get(p.id, [])
        demand = sum(r.qty_per_assembly * r.assembly.planned_qty
                     for r in rows)
        demand_rem = sum(r.qty_per_assembly * r.assembly.remaining
                         for r in rows)
        in_asm = sum(r.qty_per_assembly * r.assembly.assembled_qty
                     for r in rows)
        total_made = p.made_qty + in_asm
        to_make = max(0, demand_rem - p.made_qty)
        stats[p.id] = {
            'demand': demand,
            'demand_rem': demand_rem,
            'in_asm': in_asm,
            'total_made': total_made,
            'to_make': to_make,
            'status': 'Готово' if to_make == 0 else 'В работе',
        }
    return stats



def _consume_component(item, consumed_qty):
    if item.part_id:
        stock, name = item.part.made_qty, item.part.name
    else:
        stock = item.child_assembly.assembled_qty
        name = f'подсборка «{item.child_assembly.name}»'
    new_qty = stock - consumed_qty
    shortage = max(0, -new_qty)
    new_qty = max(0, new_qty)
    if item.part_id:
        item.part.made_qty = new_qty
    else:
        item.child_assembly.assembled_qty = new_qty
    return name, shortage


def apply_stock_recalc(session, assembly, old_assembled, new_assembled):
    """Пересчитывает складские остатки компонентов сборки после изменения
    количества готовых сборок с old_assembled на new_assembled.

    Прирост «Собрано» списывает компоненты со склада
    (qty_per_assembly × прирост): детали — из part.made_qty,
    подсборки — из assembled_qty вложенной сборки (готовые подсборки —
    складская единица). Уменьшение возвращает их на склад.
    Остаток не уходит в минус: нехватка обрезается до нуля и попадает
    в возвращаемый отчёт {название компонента: нехватка, шт.}.
    Пустой отчёт — пересчёт прошёл точно либо изменений не было."""
    delta = new_assembled - old_assembled
    if delta == 0:
        return {}
    items = (session.query(BOMItem)
             .filter_by(assembly_id=assembly.id)
             .options(joinedload(BOMItem.part),
                      joinedload(BOMItem.child_assembly))
             .all())
    shortages = {}
    for it in items:
        name, shortage = _consume_component(
            it, delta * it.qty_per_assembly)
        if shortage:
            shortages[name] = shortage
    return shortages


def apply_bom_qty_recalc(item, old_qty, new_qty):
    """Пересчитывает остаток компонента после изменения его нормы на сборку.

    Разница норм применяется только к уже собранным экземплярам. Возвращает
    отчёт о нехватке в том же формате, что и apply_stock_recalc."""
    consumed_qty = ((new_qty - old_qty)
                    * item.assembly.assembled_qty)
    if consumed_qty == 0:
        return {}
    name, shortage = _consume_component(item, consumed_qty)
    return {name: shortage} if shortage else {}


def assembly_difficult(session, assembly, seen=None):
    """Суммарная сложность сборки с учётом вложенных компонентов.

    Складность детали учитывается один раз на единицу количества,
    сложность подсборки — рекурсивно: её собственная сложность плюс
    вложенные компоненты. Циклы в данных не зацикливают расчёт."""
    if assembly.id in (seen or set()):
        return 0
    seen = {*(seen or set()), assembly.id}
    items = (session.query(BOMItem)
             .filter_by(assembly_id=assembly.id)
             .options(joinedload(BOMItem.part),
                      joinedload(BOMItem.child_assembly))
             .all())
    total = assembly.difficult
    for item in items:
        component = (item.part.difficult if item.part_id
                     else assembly_difficult(session,
                                             item.child_assembly, seen))
        total += item.qty_per_assembly * component
    return total


def assembly_demand(session, assembly):
    """Сколько таких сборок требуют родительские сборки по их планам.

    Для подсборки: сумма qty_per_assembly × planned_qty по всем сборкам,
    в чей состав она входит."""
    rows = (session.query(BOMItem)
            .filter_by(child_assembly_id=assembly.id)
            .options(joinedload(BOMItem.assembly))
            .all())
    return sum(r.qty_per_assembly * r.assembly.planned_qty for r in rows)


def assembly_descendants(session, assembly_id):
    """Все сборки, входящие в состав данной на любом уровне вложенности.

    Используется, чтобы исключить самовложение и циклы при редактировании
    состава."""
    links = (session.query(BOMItem)
             .filter(BOMItem.child_assembly_id.isnot(None))
             .all())
    children = {}
    for l in links:
        children.setdefault(l.assembly_id, set()).add(l.child_assembly_id)
    seen, stack = set(), [assembly_id]
    while stack:
        for c in children.get(stack.pop(), ()):
            if c not in seen:
                seen.add(c)
                stack.append(c)
    return seen


def resolve_type_id(session, raw):
    """Принимает id существующего типа или введённое название.
    Новое название создаёт тип в справочнике. None/пусто — сборка без типа."""
    if raw is None:
        return None
    if isinstance(raw, int):
        return raw
    name = str(raw).strip()
    if not name:
        return None
    t = session.query(AssemblyType).filter_by(name=name).first()
    if t:
        return t.id
    t = AssemblyType(name=name)
    session.add(t)
    session.flush()
    return t.id

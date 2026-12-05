from nicegui import ui
from sqlalchemy.orm import joinedload

from calculations import (apply_bom_qty_recalc, assembly_descendants,
                          assembly_difficult)
from database import Assembly, BOMItem, Part, Session
from pages.registry import refresh, register


def _item_label(it):
    """Подпись строки состава: деталь или подсборка со значком."""
    return it.part.name if it.part_id \
        else f'⚙ {it.child_assembly.name}'


@ui.refreshable
def bom_section():
    with Session() as s:
        assemblies = s.query(Assembly).order_by(Assembly.name).all()
        rows = []
        for a in assemblies:
            items = sorted(
                s.query(BOMItem).filter_by(assembly_id=a.id)
                .options(joinedload(BOMItem.part),
                         joinedload(BOMItem.child_assembly)).all(),
                key=_item_label)
            difficult = assembly_difficult(s, a)
            comp = ', '.join(f'{_item_label(it)} {it.qty_per_assembly}шт.'
                             for it in items) or '—'
            asm_label = (f'{a.name} · {a.asm_type.name}'
                         if a.asm_type else a.name)
            rows.append({'asm_id': a.id, 'difficult': difficult,
                         'assembly': asm_label, 'parts': comp})

    if not rows:
        ui.label('Сначала добавьте сборки на вкладке «Сборки».').classes(
            'text-gray-500')
        return

    columns = [
        {'name': 'difficult', 'label': 'Ψ', 'field': 'difficult'},
        {'name': 'assembly', 'label': 'Сборка', 'field': 'assembly',
         'align': 'left'},
        {'name': 'parts', 'label': 'Детали', 'field': 'parts',
         'align': 'left'},
    ]
    table = ui.table(columns=columns, rows=rows,
                     row_key='asm_id').classes('w-full')
    table.on('rowClick',
             lambda e: edit_assembly_bom_dialog(e.args[1]['asm_id']))
    ui.label('Клик по строке — редактировать состав').classes(
        'text-xs text-gray-500')


register('bom', bom_section.refresh)


def ask_bom_qty_recalc(assembly_name, component_name, assembled_qty,
                       old_qty, new_qty, commit, on_cancel):
    difference = abs(new_qty - old_qty) * assembled_qty
    with ui.dialog() as d, ui.card():
        ui.label(f'Норма для «{component_name}» изменилась: '
                 f'{old_qty} → {new_qty} шт. на сборку.')
        ui.label(f'У сборки «{assembly_name}» уже собрано '
                 f'{assembled_qty} шт.')
        if new_qty > old_qty:
            ui.label(f'При пересчёте со склада будет списано ещё '
                     f'{difference} шт. компонента.')
        else:
            ui.label(f'При пересчёте на склад будет возвращено '
                     f'{difference} шт. компонента.')
        ui.label('Пересчитать складской остаток?')

        def do_recalc():
            d.close()
            commit(recalc=True)

        def keep_stock():
            d.close()
            commit(recalc=False)

        def cancel():
            d.close()
            on_cancel()

        with ui.row():
            ui.button('Да, пересчитать', on_click=do_recalc)
            ui.button('Нет, сохранить без пересчёта',
                      on_click=keep_stock).props('flat')
            ui.button('Отмена', on_click=cancel).props('flat')
    d.open()


def edit_assembly_bom_dialog(asm_id):
    """Диалог редактирования состава сборки: весь список компонентов внутри.

    Компонентом может быть деталь или подсборка. Саму сборку и её
    потомков (на любом уровне вложенности) выбрать нельзя — это защита
    от циклов."""
    with Session() as s:
        a = s.get(Assembly, asm_id)
        if not a:
            return
        asm_name = a.name
        forbidden = {asm_id} | assembly_descendants(s, asm_id)
        part_opts = {p.id: p.name
                     for p in s.query(Part).order_by(Part.name).all()}
        q_sub = (s.query(Assembly)
                 .filter(Assembly.is_subassembly.is_(True),
                         Assembly.id.notin_(forbidden))
                 .order_by(Assembly.name))
        sub_opts = {sa.id: sa.name for sa in q_sub}

    # Ключи 'p<id>' / 'a<id>' различают тип компонента и не дают id совпасть
    comp_opts = {f'p{k}': v for k, v in part_opts.items()}
    comp_opts.update({f'a{k}': f'⚙ {v}' for k, v in sub_opts.items()})

    if not comp_opts:
        ui.notify('Сначала добавьте детали (вкладка «Детали») или '
                  'подсборки (вкладка «Сборки»)', type='warning')
        return

    with ui.dialog() as dialog, ui.card():
        ui.label(f'Состав сборки «{asm_name}»').classes('text-lg font-bold')

        def commit_qty(item_id, new_qty, recalc):
            with Session() as s:
                item = s.get(BOMItem, item_id)
                if not item:
                    return
                shortages = (apply_bom_qty_recalc(
                    item, item.qty_per_assembly, new_qty) if recalc else {})
                item.qty_per_assembly = new_qty
                s.commit()
            items_list.refresh()
            refresh('parts', 'dynamics')
            if recalc and shortages:
                detail = '; '.join(f'{name}: нехватка {qty} шт.'
                                   for name, qty in shortages.items())
                ui.notify('Количество сохранено. Остаток пересчитан: '
                          + detail + ', остаток обнулён.',
                          type='warning', multi_line=True)
            elif recalc:
                ui.notify('Количество сохранено, остаток пересчитан',
                          type='positive')
            else:
                ui.notify('Количество сохранено', type='positive')

        def request_qty_change(item_id, new_qty):
            with Session() as s:
                item = s.get(BOMItem, item_id)
                if not item:
                    return
                old_qty = item.qty_per_assembly
                assembled_qty = item.assembly.assembled_qty
                component_name = item.component_name
            if assembled_qty and old_qty != new_qty:
                ask_bom_qty_recalc(
                    asm_name, component_name, assembled_qty, old_qty, new_qty,
                    lambda recalc: commit_qty(item_id, new_qty, recalc),
                    items_list.refresh)
            else:
                commit_qty(item_id, new_qty, recalc=False)

        @ui.refreshable
        def items_list():
            with Session() as s:
                assembly = s.get(Assembly, asm_id)
                items = sorted(
                    s.query(BOMItem).filter_by(assembly_id=asm_id)
                    .options(joinedload(BOMItem.part),
                             joinedload(BOMItem.child_assembly)).all(),
                    key=_item_label)
                component_difficults = {}
                total = assembly.difficult if assembly else 0
                for it in items:
                    difficult = (it.part.difficult if it.part_id
                                 else assembly_difficult(
                                     s, it.child_assembly))
                    component_difficults[it.id] = (
                        difficult * it.qty_per_assembly if it.part_id
                        else difficult)
                    total += it.qty_per_assembly * difficult
            if not items:
                ui.label('Состав пуст — добавьте компоненты ниже.').classes(
                    'text-gray-500')
            for it in items:
                with ui.row().classes('items-center w-full'):
                    ui.label(_item_label(it)).classes('w-48')
                    ui.label(f'Ψ {component_difficults[it.id]}').classes(
                        'w-16')
                    qty = ui.number(value=it.qty_per_assembly, min=1,
                                    format='%d').classes('w-24')

                    def save_qty(_, item_id=it.id, q=qty):
                        if q.value is None or int(q.value) < 1:
                            ui.notify('Количество должно быть не меньше 1',
                                      type='negative')
                            items_list.refresh()
                        else:
                            request_qty_change(item_id, int(q.value))

                    qty.on('change', save_qty)
                    ui.button(icon='delete',
                              on_click=lambda _, i=it.id: del_item(i)
                              ).props('flat dense color=negative')
            ui.separator()
            with ui.row().classes('items-center justify-between w-full'):
                ui.label('Итого').classes('font-bold')
                ui.label(f'Ψ {total}').classes('font-bold')

        def del_item(item_id):
            with Session() as s:
                it = s.get(BOMItem, item_id)
                if it:
                    s.delete(it)
                    s.commit()
            items_list.refresh()
            refresh('parts', 'dynamics')

        items_list()

        def add():
            # --- валидация ---
            if sel.value is None:
                ui.notify('Выберите компонент', type='warning')
                return
            if qty_new.value is None or int(qty_new.value) < 1:
                ui.notify('Количество должно быть не меньше 1',
                          type='negative')
                return
            kind, cid = sel.value[0], int(sel.value[1:])
            with Session() as s:
                q = s.query(BOMItem).filter_by(assembly_id=asm_id)
                existing = (q.filter_by(part_id=cid).first() if kind == 'p'
                            else q.filter_by(child_assembly_id=cid).first())
                if existing:
                    item_id = existing.id
                else:
                    s.add(BOMItem(
                        assembly_id=asm_id,
                        part_id=cid if kind == 'p' else None,
                        child_assembly_id=cid if kind == 'a' else None,
                        qty_per_assembly=int(qty_new.value)))
                    s.commit()
                    ui.notify('Компонент добавлен в состав', type='positive')
                    items_list.refresh()
                    refresh('parts', 'dynamics')
                    return
            request_qty_change(item_id, int(qty_new.value))

        with ui.row().classes('items-center w-full'):
            sel = ui.select(comp_opts, label='Компонент (⚙ — подсборка)'
                            ).classes('grow')
            qty_new = ui.number('Кол-во', value=1, min=1,
                                format='%d').classes('w-24')
            ui.button('Добавить', on_click=add).props('dense')
        ui.button('Готово', on_click=dialog.close).props('flat')

    def refresh_on_close(e):
        if not e.value:
            bom_section.refresh()

    dialog.on_value_change(refresh_on_close)
    dialog.open()

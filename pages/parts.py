from nicegui import ui

from calculations import completion_percent, parts_stats
from database import BOMItem, Part, Session
from pages.registry import refresh, register


ui.add_css('''
    .parts-table thead th { text-align: left; }
    .progress-table .progress-cell {
        background: linear-gradient(to right, rgba(76, 175, 80, 0.28)
            var(--progress), transparent var(--progress));
    }
''', shared=True)


@ui.refreshable
def parts_table():
    with Session() as s:
        parts = s.query(Part).order_by(Part.name).all()
        stats = parts_stats(s, parts)
        rows = [{
            'id': p.id,
            'name': p.name,
            'difficult': p.difficult,
            'made': p.made_qty,
            'progress': (f"{stats[p.id]['demand']} / "
                         f"{stats[p.id]['total_made']} / "
                         f"{stats[p.id]['to_make']}"),
            'progress_percent': completion_percent(
                stats[p.id]['total_made'], stats[p.id]['demand']),
            'in_asm': stats[p.id]['in_asm'],
            'status': stats[p.id]['status'],
        } for p in parts]

    columns = [
        {'name': 'difficult', 'label': 'Ψ', 'field': 'difficult'},
        {'name': 'name', 'label': 'Деталь', 'field': 'name', 'align': 'left'},
        {'name': 'made', 'label': 'На складе', 'field': 'made'},
        {'name': 'progress', 'label': 'План / Готово / Осталось',
         'field': 'progress', 'align': 'left'},
        {'name': 'in_asm', 'label': 'В сборках', 'field': 'in_asm'},
        {'name': 'status', 'label': 'Статус', 'field': 'status'},
    ]
    table = (ui.table(columns=columns, rows=rows, row_key='id')
             .classes('w-full parts-table progress-table'))
    for field, event in [('made', 'update-made'),
                         ('difficult', 'update-difficult')]:
        table.add_slot(f'body-cell-{field}', f'''
            <q-td :props="props" @click.stop>
                <q-input :model-value="props.row.{field}" type="text"
                         inputmode="numeric" pattern="[0-9]*" dense outlined
                         input-class="text-right" style="width: 6rem"
                         @keydown.enter.prevent="$parent.$emit('{event}', props.row.id, $event.target.value)"
                         @change="$parent.$emit('{event}', props.row.id, $event)" />
            </q-td>
        ''')
        table.on(event, lambda e, f=field: _save_inline_number(
            e.args[0], 'made_qty' if f == 'made' else 'difficult', e.args[1]))
    table.add_slot('body-cell-progress', '''
        <q-td :props="props" class="progress-cell"
              :style="{ '--progress': props.row.progress_percent + '%' }">
            {{ props.row.progress }}
        </q-td>
    ''')
    table.on('rowClick', lambda e: edit_part_dialog(e.args[1]['id']))
    ui.label('Клик по строке — редактировать; склад и сложность сохраняются '
             'в таблице по Enter').classes('text-xs text-gray-500')


register('parts', parts_table.refresh)


def _save_inline_number(part_id, field, value):
    labels = {'made_qty': '«На складе»', 'difficult': '«Сложность»'}
    try:
        number = float(value)
        parsed = int(number)
        if number != parsed or parsed < 0:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        verb = 'должна' if field == 'difficult' else 'должно'
        ui.notify(f'{labels[field]} {verb} быть целым числом не меньше 0',
                  type='negative')
        parts_table.refresh()
        return

    with Session() as s:
        part = s.get(Part, part_id)
        if part:
            setattr(part, field, parsed)
            s.commit()
    parts_table.refresh()
    refresh('assemblies', 'bom', 'dynamics')


def edit_part_dialog(part_id=None):
    with Session() as s:
        part = s.get(Part, part_id) if part_id else None
        name_val = part.name if part else ''
        made_val = part.made_qty if part else 0
        difficult_val = part.difficult if part else 0

    with ui.dialog() as dialog, ui.card():
        ui.label('Редактировать деталь' if part_id else 'Новая деталь')
        name = ui.input('Название', value=name_val)
        made = ui.number('На складе (шт.)', value=made_val, min=0, format='%d')
        difficult = ui.number('Сложность', value=difficult_val, min=0, step=1,
                              format='%d')

        def save():
            new_name = (name.value or '').strip()
            # --- валидация ---
            if not new_name:
                ui.notify('Название не может быть пустым', type='negative')
                return
            if made.value is None or int(made.value) < 0:
                ui.notify('«На складе» не может быть отрицательным',
                          type='negative')
                return
            if (difficult.value is None or difficult.value < 0
                    or int(difficult.value) != difficult.value):
                ui.notify('«Сложность» должна быть целым числом не меньше 0',
                          type='negative')
                return
            with Session() as s:
                dup = s.query(Part).filter(Part.name == new_name,
                                           Part.id != (part_id or 0)).first()
                if dup:
                    ui.notify(f'Деталь «{new_name}» уже существует',
                              type='negative')
                    return
                p = s.get(Part, part_id) if part_id else Part()
                p.name = new_name
                p.made_qty = int(made.value or 0)
                p.difficult = int(difficult.value)
                if not part_id:
                    s.add(p)
                s.commit()
            dialog.close()
            parts_table.refresh()
            refresh('assemblies', 'bom', 'dynamics')

        with ui.row():
            ui.button('Сохранить', on_click=save)
            if part_id:
                ui.button('Удалить', on_click=lambda: confirm_delete_part(
                    part_id, dialog)).props('flat color=negative')
            ui.button('Отмена', on_click=dialog.close).props('flat')
    dialog.open()


def confirm_delete_part(part_id, parent_dialog=None):
    with Session() as s:
        part = s.get(Part, part_id)
        name = part.name if part else ''
        used_in = s.query(BOMItem).filter_by(part_id=part_id).count()

    with ui.dialog() as d, ui.card():
        ui.label(f'Удалить деталь «{name}»?')
        if used_in:
            ui.label(f'Она входит в {used_in} сборк(и). '
                     'Записи состава тоже удалятся.').classes('text-negative')

        def do_delete():
            with Session() as s:
                s.query(BOMItem).filter_by(part_id=part_id).delete()
                p = s.get(Part, part_id)
                if p:
                    s.delete(p)
                s.commit()
            d.close()
            if parent_dialog:
                parent_dialog.close()
            parts_table.refresh()
            refresh('bom', 'dynamics')
            ui.notify(f'Деталь «{name}» удалена', type='positive')

        with ui.row():
            ui.button('Да, удалить', on_click=do_delete).props('color=negative')
            ui.button('Отмена', on_click=d.close).props('flat')
    d.open()

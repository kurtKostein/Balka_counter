from collections import defaultdict

from nicegui import ui

from calculations import completion_percent, parts_stats
from database import Assembly, AssemblyType, Part, Session
from pages.registry import register


def _summary_card(title, rows, dialog_title, key):
    done = sum(row['done'] for row in rows)
    total = sum(row['total'] for row in rows)
    percent = completion_percent(done, total)
    with ui.dialog() as dialog, \
            ui.card().classes('w-[36rem] max-w-full max-h-[80vh]'):
        with ui.row().classes('items-center w-full'):
            ui.label(dialog_title).classes('text-lg font-bold grow')
            ui.button(icon='close', on_click=dialog.close).props(
                'flat dense round')
        content = ui.column().classes('w-full gap-2 overflow-auto')

    def open_detail():
        content.clear()
        with content:
            _progress_rows(rows)
        dialog.open()

    with ui.card().classes('grow'):
        with ui.row().classes('items-center w-full'):
            ui.label(title).classes('text-lg font-bold grow')
            ui.button('Детализация', on_click=open_detail).props(
                'flat dense').mark(f'detail-{key}')
        with ui.row().classes('items-center w-full gap-3'):
            ui.linear_progress(value=percent / 100,
                               show_value=False).classes('grow')
            ui.label(f'{percent}%').classes('text-xl font-bold')
        ui.label(f'{done} / {total}').classes('text-sm text-gray-500')


def _progress_rows(rows):
    if not rows:
        ui.label('Нет данных').classes('text-gray-500')
        return
    for row in rows:
        with ui.row().classes('items-center w-full gap-3'):
            ui.label(row['name']).classes('w-40 truncate')
            ui.linear_progress(value=row['percent'] / 100,
                               show_value=False).classes('grow')
            ui.label(f"{row['percent']}%").classes('w-12 text-right')
            ui.label(f"{row['done']} / {row['total']}").classes(
                'w-20 text-right text-xs text-gray-500')


def _type_rows_card(title, type_rows, dialog_title):
    done = sum(row['done'] for row in type_rows)
    total = sum(row['total'] for row in type_rows)
    with ui.dialog() as dialog, \
            ui.card().classes('w-[36rem] max-w-full max-h-[80vh]'):
        with ui.row().classes('items-center w-full'):
            ui.label(dialog_title).classes('text-lg font-bold grow')
            ui.button(icon='close', on_click=dialog.close).props(
                'flat dense round')
        content = ui.column().classes('w-full gap-2 overflow-auto')

    def open_detail():
        content.clear()
        with content:
            if not type_rows:
                ui.label('Нет данных').classes('text-gray-500')
            else:
                for row in type_rows:
                    with ui.row().classes('items-center w-full gap-3'):
                        ui.label(row['name']).classes('w-40 truncate')
                        ui.linear_progress(
                            value=row['percent'] / 100,
                            show_value=False).classes('grow')
                        ui.label(f"{row['percent']}%").classes(
                            'w-12 text-right')
                        ui.label(
                            f"готово {row['done']} / осталось {row['remaining']}"
                        ).classes('w-40 text-right text-xs text-gray-500')
        dialog.open()

    with ui.card().classes('grow'):
        with ui.row().classes('items-center w-full'):
            ui.label(title).classes('text-lg font-bold grow')
            ui.button('Детализация', on_click=open_detail).props(
                'flat dense').mark('detail-assembly-types')
        ui.label(f'готово {done} / осталось {total - done}').classes(
            'text-sm text-gray-500')


@ui.refreshable
def dynamics_section():
    with Session() as s:
        parts = s.query(Part).order_by(Part.name).all()
        stats = parts_stats(s, parts)
        part_rows = [{
            'name': p.name,
            'percent': completion_percent(stats[p.id]['total_made'],
                                          stats[p.id]['demand']),
            'done': stats[p.id]['total_made'],
            'total': stats[p.id]['demand'],
        } for p in parts]

        assemblies = s.query(Assembly).order_by(Assembly.name).all()
        assembly_rows = [{
            'name': a.name,
            'percent': completion_percent(a.assembled_qty, a.planned_qty),
            'done': a.assembled_qty,
            'total': a.planned_qty,
        } for a in assemblies]

        type_done = defaultdict(int)
        type_planned = defaultdict(int)
        for a in assemblies:
            if a.type_id is None:
                continue
            type_done[a.type_id] += a.assembled_qty
            type_planned[a.type_id] += a.planned_qty
        types = {t.id: t.name
                 for t in s.query(AssemblyType).order_by(AssemblyType.name)}
        type_rows = [{
            'name': types[tid],
            'percent': completion_percent(type_done[tid], type_planned[tid]),
            'done': type_done[tid],
            'total': type_planned[tid],
            'remaining': max(0, type_planned[tid] - type_done[tid]),
        } for tid in sorted(types, key=lambda i: types[i])
                 if tid in type_planned]

    with ui.row().classes('w-full gap-4'):
        _summary_card('Детали — всего', part_rows, 'Детали', 'parts')
        _summary_card('Сборки — всего', assembly_rows, 'Сборки', 'assemblies')
        _type_rows_card('Сборки по типам', type_rows, 'Сборки по типам')


register('dynamics', dynamics_section.refresh)

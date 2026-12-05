from nicegui import ui

from calculations import completion_percent, parts_stats
from database import Assembly, Part, Session
from pages.registry import register


def _summary_card(title, rows):
    done = sum(row['done'] for row in rows)
    total = sum(row['total'] for row in rows)
    percent = completion_percent(done, total)
    with ui.card().classes('grow'):
        ui.label(title).classes('text-lg font-bold')
        with ui.row().classes('items-center w-full gap-3'):
            ui.linear_progress(value=percent / 100,
                               show_value=False).classes('grow')
            ui.label(f'{percent}%').classes('text-xl font-bold')
        ui.label(f'{done} / {total}').classes('text-sm text-gray-500')


def _progress_block(title, rows):
    ui.label(title).classes('text-lg font-bold')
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

    with ui.row().classes('w-full gap-4'):
        _summary_card('Детали — всего', part_rows)
        _summary_card('Сборки — всего', assembly_rows)

    with ui.row().classes('w-full items-start gap-8'):
        with ui.column().classes('grow gap-2'):
            _progress_block('Детали', part_rows)
        with ui.column().classes('grow gap-2'):
            _progress_block('Сборки', assembly_rows)


register('dynamics', dynamics_section.refresh)

import os
from datetime import datetime

from nicegui import ui, run
from sqlalchemy.orm import joinedload

from calculations import parts_stats
from database import Assembly, BOMItem, Part, Session

# Требуется: pip install gspread google-auth
# И файл сервисного аккаунта credentials.json рядом с app.py
CREDENTIALS_FILE = os.getenv('GOOGLE_CREDENTIALS', 'credentials.json')
SPREADSHEET_NAME = os.getenv('GOOGLE_SHEET_NAME', 'Учёт сборок и деталей')
SHARE_WITH = os.getenv('GOOGLE_SHARE_EMAIL', '')   # ваш gmail для доступа


def build_export_data():
    """Готовит три набора строк: Детали, Сборки, Состав сборок."""
    with Session() as s:
        parts = s.query(Part).order_by(Part.name).all()
        stats = parts_stats(s, parts)
        parts_rows = [['Деталь', 'Сложность', 'Нужно всего',
                       'На несобранные', 'На складе', 'В сборках',
                       'Изготовлено всего', 'Осталось', 'Статус']]
        for p in parts:
            st = stats[p.id]
            parts_rows.append([
                p.name, p.difficult, st['demand'], st['demand_rem'],
                p.made_qty, st['in_asm'], st['total_made'],
                st['to_make'], st['status'],
            ])

        asm = s.query(Assembly).order_by(Assembly.name).all()
        asm_rows = [['Сборка', 'Сложность', 'Тип', 'План', 'Собрано',
                     'Осталось']]
        for a in asm:
            asm_rows.append([a.name, a.difficult,
                             a.asm_type.name if a.asm_type else '',
                             a.planned_qty, a.assembled_qty, a.remaining])

        bom_rows = [['Сборка', 'Тип', 'Компонент', 'Кол-во на сборку',
                     'Всего по плану']]
        items = (s.query(BOMItem)
                 .options(joinedload(BOMItem.assembly),
                          joinedload(BOMItem.part),
                          joinedload(BOMItem.child_assembly))
                 .all())
        items.sort(key=lambda it: (it.assembly.name, it.id))
        for it in items:
            a = it.assembly
            comp = it.part.name if it.part_id \
                else f'⚙ {it.child_assembly.name}'
            bom_rows.append([a.name,
                             a.asm_type.name if a.asm_type else '',
                             comp, it.qty_per_assembly,
                             it.qty_per_assembly * a.planned_qty])

    return {'Детали': parts_rows, 'Сборки': asm_rows,
            'Состав сборок': bom_rows}


def export_to_google_sheets():
    """Выгружает все таблицы в Google Таблицы. Возвращает ссылку."""
    import gspread
    from google.oauth2.service_account import Credentials

    if not os.path.exists(CREDENTIALS_FILE):
        raise FileNotFoundError(
            f'Не найден файл ключа «{CREDENTIALS_FILE}». '
            'Создайте сервисный аккаунт в Google Cloud и скачайте JSON.')

    scopes = ['https://www.googleapis.com/auth/spreadsheets',
              'https://www.googleapis.com/auth/drive']
    creds = Credentials.from_service_account_file(CREDENTIALS_FILE,
                                                  scopes=scopes)
    client = gspread.authorize(creds)

    try:
        sh = client.open(SPREADSHEET_NAME)
    except gspread.SpreadsheetNotFound:
        sh = client.create(SPREADSHEET_NAME)
        if SHARE_WITH:
            sh.share(SHARE_WITH, perm_type='user', role='writer')

    data = build_export_data()
    for title, rows in data.items():
        try:
            ws = sh.worksheet(title)
            ws.clear()
        except gspread.WorksheetNotFound:
            ws = sh.add_worksheet(title=title, rows=max(len(rows) + 10, 50),
                                  cols=max(len(rows[0]) + 2, 10))
        ws.update(values=rows, range_name='A1')
        ws.format('1:1', {'textFormat': {'bold': True}})

    # убираем пустой лист «Sheet1», если он остался от создания
    for ws in sh.worksheets():
        if ws.title not in data and ws.row_count and not ws.get_all_values():
            sh.del_worksheet(ws)

    stamp = datetime.now().strftime('%d.%m.%Y %H:%M')
    return sh.url, stamp


async def do_export():
    n = ui.notification('Выгружаю в Google Таблицы…', spinner=True,
                        timeout=None)
    try:
        url, stamp = await run.io_bound(export_to_google_sheets)
    except Exception as e:
        n.dismiss()
        ui.notify(f'Ошибка экспорта: {e}', type='negative',
                  multi_line=True, close_button='OK')
        return
    n.dismiss()
    ui.notify(f'Готово! Выгружено {stamp}', type='positive')
    with ui.dialog() as d, ui.card():
        ui.label('Данные выгружены в Google Таблицы').classes('font-bold')
        ui.link('Открыть таблицу', url, new_tab=True)
        ui.button('Закрыть', on_click=d.close).props('flat')
    d.open()

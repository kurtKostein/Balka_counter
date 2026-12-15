"""Параметр сложности: интерфейс и обмен с Google Таблицами."""

import asyncio

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import export
import import_data
from database import Assembly, Base, BOMItem, Part
from pages import assemblies, bom, parts


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path}/test.db')
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)


def number_with(user, value):
    return next(element for element in user.find(kind=ui.number).elements
                if element.value == value)


def test_part_inline_numbers_layout(db, monkeypatch):
    monkeypatch.setattr(parts, 'Session', db)
    monkeypatch.setattr(parts, 'refresh', lambda *names: None)
    with db() as s:
        part = Part(name='Вал', made_qty=3, difficult=2)
        assembly = Assembly(name='Привод', planned_qty=5, assembled_qty=2)
        s.add_all([part, assembly])
        s.flush()
        s.add(BOMItem(assembly_id=assembly.id, part_id=part.id,
                      qty_per_assembly=3))
        s.commit()
        part_id = part.id

    def page():
        parts.parts_table()

    async def scenario():
        async with user_simulation(root=page) as user:
            await user.open('/')
            table = next(iter(user.find(kind=ui.table).elements))
            assert [column['name'] for column in table.columns] == [
                'difficult', 'name', 'made', 'progress', 'in_asm', 'status']
            assert table.columns[2]['label'] == 'На складе'
            assert table.columns[3]['label'] == 'План / Готово / Осталось'
            assert table.columns[3]['align'] == 'left'
            assert table.rows[0]['progress'] == '15 / 9 / 6'
            assert table.rows[0]['progress_percent'] == 60
            assert {'body-cell-made', 'body-cell-difficult',
                    'body-cell-progress'} <= set(table.slots)
            for field, event in [('made', 'update-made'),
                                 ('difficult', 'update-difficult')]:
                template = table.slots[f'body-cell-{field}'].template
                assert f"@keydown.enter.prevent=\"$parent.$emit('{event}', props.row.id, $event.target.value)\"" in template
                assert f"@change=\"$parent.$emit('{event}', props.row.id, $event)\"" in template

            user.find(kind=ui.table).trigger('update-made', [part_id, '7'])
            await asyncio.sleep(0)
            with db() as s:
                assert s.get(Part, part_id).made_qty == 7
            table = next(iter(user.find(kind=ui.table).elements))
            assert table.rows[0]['made'] == 7
            assert table.rows[0]['progress'] == '15 / 13 / 2'
            assert table.rows[0]['progress_percent'] == 87

            user.find(kind=ui.table).trigger(
                'update-difficult', [part_id, '7'])
            await asyncio.sleep(0)
            with db() as s:
                assert s.get(Part, part_id).difficult == 7
            table = next(iter(user.find(kind=ui.table).elements))
            assert table.rows[0]['difficult'] == 7

            for invalid in ('2.5', '-1', ''):
                user.find(kind=ui.table).trigger(
                    'update-difficult', [part_id, invalid])
                await asyncio.sleep(0)
                with db() as s:
                    assert s.get(Part, part_id).difficult == 7
            await user.should_not_see('Редактировать деталь')

    asyncio.run(scenario())


def test_part_difficult_dialog(db, monkeypatch):
    monkeypatch.setattr(parts, 'Session', db)
    monkeypatch.setattr(parts, 'refresh', lambda *names: None)
    with db() as s:
        part = Part(name='Вал', made_qty=3, difficult=2)
        s.add(part)
        s.commit()
        part_id = part.id

    def page():
        parts.parts_table()

    async def scenario():
        async with user_simulation(root=page) as user:
            await user.open('/')
            user.find(kind=ui.table).trigger(
                'rowClick', [None, {'id': part_id}])
            await user.should_see('Редактировать деталь')
            difficult = number_with(user, 2)
            difficult.value = 7
            user.find('Сохранить').click()
            await asyncio.sleep(0)
            with db() as s:
                assert s.get(Part, part_id).difficult == 7
            table = next(iter(user.find(kind=ui.table).elements))
            assert table.rows[0]['difficult'] == 7

            user.find(kind=ui.table).trigger(
                'rowClick', [None, {'id': part_id}])
            await user.should_see('Редактировать деталь')
            difficult = number_with(user, 7)
            for invalid in (2.5, -1):
                difficult.value = invalid
                user.find('Сохранить').click()
                await asyncio.sleep(0)
                with db() as s:
                    assert s.get(Part, part_id).difficult == 7

    asyncio.run(scenario())


def test_assembly_difficult_table_and_dialog(db, monkeypatch):
    monkeypatch.setattr(assemblies, 'Session', db)
    monkeypatch.setattr(assemblies, 'refresh', lambda *names: None)
    with db() as s:
        assembly = Assembly(name='Привод', planned_qty=1, difficult=3)
        s.add(assembly)
        s.commit()
        assembly_id = assembly.id

    def page():
        assemblies.assemblies_table()

    async def scenario():
        async with user_simulation(root=page) as user:
            await user.open('/')
            table = next(iter(user.find(kind=ui.table).elements))
            assert [column['name'] for column in table.columns[:2]] == [
                'difficult', 'name']
            assert table.columns[0]['label'] == 'Ψ'
            assert table.rows[0]['difficult'] == 3

            user.find(kind=ui.table).trigger(
                'rowClick', [None, {'id': assembly_id}])
            await user.should_see('Редактировать сборку')
            difficult = number_with(user, 3)
            difficult.value = 5
            user.find('Сохранить').click()
            await asyncio.sleep(0)
            with db() as s:
                assert s.get(Assembly, assembly_id).difficult == 5
            table = next(iter(user.find(kind=ui.table).elements))
            assert [column['name'] for column in table.columns[:2]] == [
                'difficult', 'name']
            assert table.columns[0]['label'] == 'Ψ'
            assert table.rows[0]['difficult'] == 5

            user.find(kind=ui.table).trigger(
                'rowClick', [None, {'id': assembly_id}])
            await user.should_see('Редактировать сборку')
            difficult = number_with(user, 5)
            for invalid in (1.5, -1):
                difficult.value = invalid
                user.find('Сохранить').click()
                await asyncio.sleep(0)
                with db() as s:
                    assert s.get(Assembly, assembly_id).difficult == 5

    asyncio.run(scenario())


def test_bom_difficult_column_sums_components_with_qty(db, monkeypatch):
    monkeypatch.setattr(bom, 'Session', db)
    with db() as s:
        part = Part(name='Вал', difficult=2)
        bolt = Part(name='Болт', difficult=1)
        child = Assembly(name='Узел', planned_qty=1, difficult=5,
                         is_subassembly=True)
        parent = Assembly(name='Привод', planned_qty=1, difficult=3)
        s.add_all([part, bolt, child, parent])
        s.flush()
        s.add_all([
            BOMItem(assembly_id=parent.id, part_id=part.id,
                    qty_per_assembly=4),
            BOMItem(assembly_id=child.id, part_id=bolt.id,
                    qty_per_assembly=2),
            BOMItem(assembly_id=parent.id, child_assembly_id=child.id,
                    qty_per_assembly=2),
        ])
        s.commit()
        parent_id = parent.id

    def page():
        bom.bom_section()

    async def scenario():
        async with user_simulation(root=page) as user:
            await user.open('/')
            table = next(iter(user.find(kind=ui.table).elements))
            assert [column['name'] for column in table.columns[:2]] == [
                'difficult', 'assembly']
            assert table.columns[0]['label'] == 'Ψ'
            expected = 3 + 2 * 4 + 2 * (5 + 1 * 2)
            assert table.rows[0]['difficult'] == expected

    asyncio.run(scenario())


def test_bom_dialog_shows_component_difficult_and_total(db, monkeypatch):
    monkeypatch.setattr(bom, 'Session', db)
    with db() as s:
        part = Part(name='Вал', difficult=2)
        bolt = Part(name='Болт', difficult=1)
        child = Assembly(name='Узел', planned_qty=1, difficult=5,
                         is_subassembly=True)
        parent = Assembly(name='Привод', planned_qty=1, difficult=3)
        s.add_all([part, bolt, child, parent])
        s.flush()
        s.add_all([
            BOMItem(assembly_id=parent.id, part_id=part.id,
                    qty_per_assembly=4),
            BOMItem(assembly_id=child.id, part_id=bolt.id,
                    qty_per_assembly=2),
            BOMItem(assembly_id=parent.id, child_assembly_id=child.id,
                    qty_per_assembly=2),
        ])
        s.commit()
        parent_id = parent.id

    def page():
        bom.bom_section()

    async def scenario():
        async with user_simulation(root=page) as user:
            await user.open('/')
            user.find(kind=ui.table).trigger(
                'rowClick', [None, {'asm_id': parent_id}])
            await user.should_see('Состав сборки «Привод»')
            labels = [element.text
                      for element in user.find(kind=ui.label).elements]
            assert 'Ψ 8' in labels
            assert 'Ψ 7' in labels
            assert 'Ψ 25' in labels

            quantity = number_with(user, 4)
            quantity.value = 5
            user.find(kind=ui.number).trigger('change')
            await asyncio.sleep(0)
            labels = [element.text
                      for element in user.find(kind=ui.label).elements]
            assert 'Ψ 10' in labels
            assert 'Ψ 27' in labels

    asyncio.run(scenario())


def test_export_import_round_trip_preserves_difficult(db, monkeypatch):
    monkeypatch.setattr(export, 'Session', db)
    monkeypatch.setattr(import_data, 'Session', db)
    with db() as s:
        part = Part(name='Вал', made_qty=5, difficult=4)
        assembly = Assembly(name='Привод', planned_qty=2, assembled_qty=1,
                            difficult=7)
        s.add_all([part, assembly])
        s.flush()
        s.add(BOMItem(assembly_id=assembly.id, part_id=part.id,
                      qty_per_assembly=2))
        s.commit()

    data = export.build_export_data()
    assert data[export_data_title('parts')][1][1] == 4
    assert data[export_data_title('assemblies')][1][1] == 7

    with db() as s:
        s.query(Part).one().difficult = 0
        s.query(Assembly).one().difficult = 0
        s.commit()
    report = import_data.apply_import(data)

    with db() as s:
        assert s.query(Part).one().difficult == 4
        assert s.query(Assembly).one().difficult == 7
    assert report.parts_updated == 1
    assert report.assemblies_updated == 1
    assert not report.warnings


def export_data_title(kind):
    return (import_data.SHEET_PARTS if kind == 'parts'
            else import_data.SHEET_ASM)


def test_import_without_difficult_column_preserves_existing(db, monkeypatch):
    monkeypatch.setattr(import_data, 'Session', db)
    with db() as s:
        s.add_all([Part(name='Вал', made_qty=1, difficult=6),
                   Assembly(name='Привод', planned_qty=1, difficult=8)])
        s.commit()
    data = {
        import_data.SHEET_PARTS: [
            ['Деталь', 'На складе'],
            ['Вал', 1], ['Шестерня', 2],
        ],
        import_data.SHEET_ASM: [
            ['Сборка', 'Тип', 'План', 'Собрано'],
            ['Привод', '', 1, 0], ['Узел', '', 1, 0],
        ],
        import_data.SHEET_BOM: [
            ['Сборка', 'Компонент', 'Кол-во на сборку'],
        ],
    }

    import_data.apply_import(data)

    with db() as s:
        difficult_parts = {p.name: p.difficult for p in s.query(Part)}
        difficult_asm = {a.name: a.difficult for a in s.query(Assembly)}
    assert difficult_parts == {'Вал': 6, 'Шестерня': 0}
    assert difficult_asm == {'Привод': 8, 'Узел': 0}


@pytest.mark.parametrize('invalid', [-1, 1.5])
def test_import_rejects_invalid_difficult(db, monkeypatch, invalid):
    monkeypatch.setattr(import_data, 'Session', db)
    data = {
        import_data.SHEET_PARTS: [
            ['Деталь', 'Сложность', 'На складе'],
            ['Вал', invalid, 1],
        ],
        import_data.SHEET_ASM: [
            ['Сборка', 'Сложность', 'Тип', 'План', 'Собрано'],
            ['Привод', invalid, '', 1, 0],
        ],
        import_data.SHEET_BOM: [
            ['Сборка', 'Компонент', 'Кол-во на сборку'],
        ],
    }

    report = import_data.apply_import(data)

    with db() as s:
        assert s.query(Part).count() == 0
        assert s.query(Assembly).count() == 0
    assert sum('Сложность' in warning for warning in report.warnings) == 2

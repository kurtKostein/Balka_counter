"""Тесты вкладки сборок и диалога редактирования подсборки."""

import asyncio

from nicegui import ui
from nicegui.testing.user_simulation import user_simulation
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import Assembly, Base, BOMItem
from pages import assemblies


def test_subassembly_ui_has_no_parent_demand_controls(monkeypatch, tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path}/test.db')
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    monkeypatch.setattr(assemblies, 'Session', session_factory)

    with session_factory() as session:
        child = Assembly(name='Укос', planned_qty=52, assembled_qty=28,
                         difficult=3, is_subassembly=True)
        parent = Assembly(name='Балка', planned_qty=52)
        session.add_all([child, parent])
        session.flush()
        session.add(BOMItem(assembly_id=parent.id,
                            child_assembly_id=child.id))
        session.commit()
        child_id = child.id

    def page():
        assemblies.assemblies_table()

    async def scenario():
        async with user_simulation(root=page) as user:
            await user.open('/')
            table = next(iter(user.find(kind=ui.table).elements))
            column_names = {column['name'] for column in table.columns}
            assert column_names == {'name', 'difficult', 'type', 'progress'}
            assert 'body-cell-progress' in table.slots
            child_row = next(row for row in table.rows
                             if row['id'] == child_id)
            assert child_row['difficult'] == 3
            assert child_row['progress'] == '52 / 28 / 24'
            assert child_row['progress_percent'] == 54

            user.find(kind=ui.table).trigger(
                'rowClick', [None, {'id': child_id}])
            await user.should_see('Редактировать сборку')
            buttons = [element.text for element in
                       user.find(kind=ui.button).elements]
            labels = [element.text for element in
                      user.find(kind=ui.label).elements]
            assert not any('План =' in text for text in buttons)
            assert not any('Требуется родительскими' in text
                           for text in labels)

    asyncio.run(scenario())

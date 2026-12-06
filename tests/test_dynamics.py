"""Вкладка «Динамика»: процент изготовления деталей и сборок."""

import asyncio

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from calculations import completion_percent
from database import Assembly, Base, BOMItem, Part
from pages import dynamics


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path}/test.db')
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)


@pytest.mark.parametrize(('done', 'total', 'expected'), [
    (0, 10, 0),
    (5, 10, 50),
    (10, 10, 100),
    (12, 10, 100),
    (0, 0, 100),
    (3, 0, 100),
])
def test_completion_percent(done, total, expected):
    assert completion_percent(done, total) == expected


def test_dynamics_shows_summary_and_item_progress(db, monkeypatch):
    monkeypatch.setattr(dynamics, 'Session', db)
    with db() as s:
        shaft = Part(name='Вал', made_qty=3)
        gear = Part(name='Шестерня', made_qty=5)
        drive = Assembly(name='Привод', planned_qty=5, assembled_qty=2)
        frame = Assembly(name='Станина', planned_qty=10, assembled_qty=0)
        s.add_all([shaft, gear, drive, frame])
        s.flush()
        s.add_all([
            BOMItem(assembly_id=drive.id, part_id=shaft.id,
                    qty_per_assembly=4),
            BOMItem(assembly_id=frame.id, part_id=gear.id,
                    qty_per_assembly=1),
        ])
        s.commit()

    def page():
        dynamics.dynamics_section()

    async def scenario():
        async with user_simulation(root=page) as user:
            await user.open('/')
            labels = [element.text
                      for element in user.find(kind=ui.label).elements]
            assert 'Детали — всего' in labels
            assert 'Сборки — всего' in labels
            assert '53%' in labels
            assert '16 / 30' in labels
            assert '13%' in labels
            assert '2 / 15' in labels
            assert 'Вал' not in labels
            assert 'Привод' not in labels
            user.find(marker='detail-parts').click()
            user.find(marker='detail-assemblies').click()
            labels = [element.text
                      for element in user.find(kind=ui.label).elements]
            assert 'Вал' in labels
            assert '55%' in labels
            assert '11 / 20' in labels
            assert 'Привод' in labels
            assert '40%' in labels
            assert '2 / 5' in labels

    asyncio.run(scenario())

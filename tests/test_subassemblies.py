"""Тесты подсборок: списание готовых подсборок как складской единицы,
спрос родителей и защита от циклов."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from calculations import (apply_stock_recalc, assembly_demand,
                          assembly_descendants, parts_stats)
from database import Assembly, BOMItem, Base, Part


@pytest.fixture()
def db(tmp_path):
    """Временная SQLite-база со свежей схемой."""
    engine = create_engine(f'sqlite:///{tmp_path}/test.db')
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)


@pytest.fixture()
def seeded(db):
    """Схема: Агрегат → (Узел ×2), Узел → (Винт ×3). Склад винтов: 100."""
    with db() as s:
        screw = Part(name='Винт', made_qty=100)
        unit = Assembly(name='Узел', planned_qty=10, is_subassembly=True)
        agg = Assembly(name='Агрегат', planned_qty=5)
        s.add_all([screw, unit, agg])
        s.flush()
        s.add_all([
            BOMItem(assembly_id=unit.id, part_id=screw.id,
                    qty_per_assembly=3),
            BOMItem(assembly_id=agg.id, child_assembly_id=unit.id,
                    qty_per_assembly=2),
        ])
        s.commit()
        return {'screw': screw.id, 'unit': unit.id, 'agg': agg.id}


def get(db, model, oid):
    with db() as s:
        return s.get(model, oid)


def recalc(db, model, oid, old, new):
    """Пересчёт склада в отдельной сессии с коммитом.

    Повторяет поведение диалога сборки: пересчёт остатков компонентов
    плюс установка нового значения «Собрано»."""
    with db() as s:
        obj = s.get(model, oid)
        shortages = apply_stock_recalc(s, obj, old, new)
        obj.assembled_qty = new
        s.commit()
        return shortages


# ---------- списание по готовым подсборкам ----------

def test_producing_subassembly_consumes_its_parts(db, seeded):
    assert recalc(db, Assembly, seeded['unit'], 0, 7) == {}
    assert get(db, Part, seeded['screw']).made_qty == 100 - 21
    assert get(db, Assembly, seeded['unit']).assembled_qty == 7


def test_parent_assembly_consumes_child_stock_not_parts(db, seeded):
    recalc(db, Assembly, seeded['unit'], 0, 7)
    assert recalc(db, Assembly, seeded['agg'], 0, 2) == {}
    # списались готовые узлы, склад винтов не тронут
    assert get(db, Assembly, seeded['unit']).assembled_qty == 7 - 4
    assert get(db, Part, seeded['screw']).made_qty == 79


def test_reducing_parent_returns_subassemblies(db, seeded):
    recalc(db, Assembly, seeded['unit'], 0, 7)
    recalc(db, Assembly, seeded['agg'], 0, 2)
    assert recalc(db, Assembly, seeded['agg'], 2, 1) == {}
    assert get(db, Assembly, seeded['unit']).assembled_qty == 5


def test_subassembly_shortage_is_clipped_and_reported(db, seeded):
    recalc(db, Assembly, seeded['unit'], 0, 7)
    # нужно 5 × 2 = 10 узлов, на складе 7 — нехватка 3
    assert recalc(db, Assembly, seeded['agg'], 0, 5) == \
        {'подсборка «Узел»': 3}
    assert get(db, Assembly, seeded['unit']).assembled_qty == 0
    # винты не тронуты: сборка агрегата требует узлы, а не детали напрямую
    assert get(db, Part, seeded['screw']).made_qty == 79


# ---------- расчёты потребности ----------

def test_part_demand_counts_via_subassembly_plan_only(db, seeded):
    """Потребность в деталях считается по плану подсборки (плоская модель):
    3 винта × план 10 = 30, независимо от плана агрегата."""
    with db() as s:
        screw = s.get(Part, seeded['screw'])
        stats = parts_stats(s, [screw])
        assert stats[screw.id]['demand'] == 30
        assert stats[screw.id]['to_make'] == 0     # 30 нужно, 100 на складе
        assert stats[screw.id]['in_asm'] == 0


def test_assembly_demand_sums_parent_plans(db, seeded):
    with db() as s:
        unit = s.get(Assembly, seeded['unit'])
        assert assembly_demand(s, unit) == 2 * 5      # Агрегат: план 5 × 2
        second = Assembly(name='Стенд', planned_qty=3)
        s.add(second)
        s.flush()
        s.add(BOMItem(assembly_id=second.id,
                      child_assembly_id=unit.id, qty_per_assembly=1))
        s.commit()
        assert assembly_demand(s, unit) == 10 + 3


# ---------- защита от циклов ----------

def test_descendants_multi_level(db):
    with db() as s:
        a = Assembly(name='A')
        b = Assembly(name='B', is_subassembly=True)
        c = Assembly(name='C', is_subassembly=True)
        s.add_all([a, b, c])
        s.flush()
        s.add_all([BOMItem(assembly_id=a.id, child_assembly_id=b.id),
                   BOMItem(assembly_id=b.id, child_assembly_id=c.id)])
        s.commit()
        assert assembly_descendants(s, a.id) == {b.id, c.id}
        assert assembly_descendants(s, c.id) == set()


def test_descendants_terminates_on_cycle(db):
    """Цикл в данных (обход UI-защиты) не должен зависнуть.
    Сборка достижима из себя через цикл, поэтому попадает в своё же
    множество потомков — для проверки запрета это безопасно."""
    with db() as s:
        a = Assembly(name='A')
        b = Assembly(name='B', is_subassembly=True)
        s.add_all([a, b])
        s.flush()
        s.add_all([BOMItem(assembly_id=a.id, child_assembly_id=b.id),
                   BOMItem(assembly_id=b.id, child_assembly_id=a.id)])
        s.commit()
        assert assembly_descendants(s, a.id) == {a.id, b.id}


# ---------- ограничения схемы ----------

def test_bom_item_requires_exactly_one_component(db):
    with db() as s:
        a = Assembly(name='A')
        s.add(a)
        s.flush()
        s.add(BOMItem(assembly_id=a.id))          # обе ссылки пусты
        with pytest.raises(IntegrityError):
            s.commit()


def test_bom_item_rejects_two_components(db):
    with db() as s:
        a = Assembly(name='A')
        p = Part(name='P')
        s.add_all([a, p])
        s.flush()
        s.add(BOMItem(assembly_id=a.id, part_id=p.id, child_assembly_id=a.id))
        with pytest.raises(IntegrityError):
            s.commit()


def test_duplicate_child_rejected(db):
    with db() as s:
        a = Assembly(name='A')
        b = Assembly(name='B', is_subassembly=True)
        s.add_all([a, b])
        s.flush()
        s.add_all([BOMItem(assembly_id=a.id, child_assembly_id=b.id),
                   BOMItem(assembly_id=a.id, child_assembly_id=b.id)])
        with pytest.raises(IntegrityError):
            s.commit()

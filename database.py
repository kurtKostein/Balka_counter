import os

from sqlalchemy import (create_engine, String, Integer, Boolean, ForeignKey,
                        UniqueConstraint, CheckConstraint, event)
from sqlalchemy.orm import (declarative_base, relationship, sessionmaker,
                            Mapped, mapped_column)

Base = declarative_base()
DB_PATH = os.getenv('BALKA_DB', 'assemblies.db')
engine = create_engine(f'sqlite:///{DB_PATH}')
Session = sessionmaker(bind=engine)


@event.listens_for(engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_conn, _):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


class Part(Base):
    __tablename__ = "parts"
    __table_args__ = (CheckConstraint("made_qty >= 0"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)
    made_qty: Mapped[int] = mapped_column(Integer, default=0)   # на складе


class AssemblyType(Base):
    __tablename__ = "assembly_types"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)


class Assembly(Base):
    __tablename__ = "assemblies"
    __table_args__ = (
        CheckConstraint("planned_qty >= 0"),
        CheckConstraint("assembled_qty >= 0"),
        CheckConstraint("assembled_qty <= planned_qty"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)
    planned_qty: Mapped[int] = mapped_column(Integer, default=1)
    assembled_qty: Mapped[int] = mapped_column(Integer, default=0)  # собрано
    is_subassembly: Mapped[bool] = mapped_column(Boolean, default=False)
    type_id: Mapped[int | None] = mapped_column(
        ForeignKey("assembly_types.id"), nullable=True)
    asm_type = relationship("AssemblyType")
    items = relationship("BOMItem", cascade="all, delete-orphan",
                         backref="assembly",
                         foreign_keys="BOMItem.assembly_id")

    @property
    def remaining(self):                      # осталось собрать
        return max(0, self.planned_qty - self.assembled_qty)


class BOMItem(Base):
    __tablename__ = "bom_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    assembly_id: Mapped[int] = mapped_column(ForeignKey("assemblies.id"))
    part_id: Mapped[int | None] = mapped_column(
        ForeignKey("parts.id"), nullable=True)
    child_assembly_id: Mapped[int | None] = mapped_column(
        ForeignKey("assemblies.id"), nullable=True)
    qty_per_assembly: Mapped[int] = mapped_column(Integer, default=1)
    part = relationship("Part")
    child_assembly = relationship("Assembly",
                                  foreign_keys=[child_assembly_id])
    __table_args__ = (
        UniqueConstraint("assembly_id", "part_id"),
        UniqueConstraint("assembly_id", "child_assembly_id"),
        CheckConstraint("qty_per_assembly >= 1"),
        CheckConstraint("(part_id IS NULL) != (child_assembly_id IS NULL)"),
    )

    @property
    def component_name(self):
        """Имя компонента: детали либо вложенной подсборки."""
        return self.part.name if self.part_id else self.child_assembly.name


def _table_columns(conn, table):
    return {row[1] for row in conn.exec_driver_sql(
        f'PRAGMA table_info({table})')}


def _migrate(conn):
    """Дополняет существующую базу схемой подсборок.

    Колонку assemblies.is_subassembly добавляет ALTER TABLE, а
    bom_items пересоздаёт — SQLite не умеет добавлять CHECK и UNIQUE
    к уже существующей таблице. Данные составов сохраняются.
    """
    tables = {r[0] for r in conn.exec_driver_sql(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    if 'assemblies' not in tables:
        return                      # новая база: create_all всё создаст
    if 'is_subassembly' not in _table_columns(conn, 'assemblies'):
        conn.exec_driver_sql(
            'ALTER TABLE assemblies '
            'ADD COLUMN is_subassembly BOOLEAN NOT NULL DEFAULT 0')
    if 'child_assembly_id' not in _table_columns(conn, 'bom_items'):
        conn.exec_driver_sql('''
            CREATE TABLE bom_items_new (
                id INTEGER NOT NULL PRIMARY KEY,
                assembly_id INTEGER NOT NULL REFERENCES assemblies (id),
                part_id INTEGER REFERENCES parts (id),
                child_assembly_id INTEGER REFERENCES assemblies (id),
                qty_per_assembly INTEGER NOT NULL DEFAULT 1,
                CONSTRAINT check_qty CHECK (qty_per_assembly >= 1),
                CONSTRAINT check_one_component
                    CHECK ((part_id IS NULL) != (child_assembly_id IS NULL)),
                UNIQUE (assembly_id, part_id),
                UNIQUE (assembly_id, child_assembly_id)
            )''')
        conn.exec_driver_sql('''
            INSERT INTO bom_items_new (id, assembly_id, part_id,
                                       qty_per_assembly)
            SELECT id, assembly_id, part_id, qty_per_assembly
            FROM bom_items''')
        conn.exec_driver_sql('DROP TABLE bom_items')
        conn.exec_driver_sql('ALTER TABLE bom_items_new RENAME TO bom_items')


with engine.begin() as conn:
    _migrate(conn)
Base.metadata.create_all(engine)

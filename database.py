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
    __table_args__ = (
        CheckConstraint("made_qty >= 0"),
        CheckConstraint("difficult >= 0"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)
    made_qty: Mapped[int] = mapped_column(Integer, default=0)   # на складе
    difficult: Mapped[int] = mapped_column(Integer, default=0,
                                           server_default='0')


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
        CheckConstraint("difficult >= 0"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)
    planned_qty: Mapped[int] = mapped_column(Integer, default=1)
    assembled_qty: Mapped[int] = mapped_column(Integer, default=0)  # собрано
    difficult: Mapped[int] = mapped_column(Integer, default=0,
                                           server_default='0')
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


Base.metadata.create_all(engine)

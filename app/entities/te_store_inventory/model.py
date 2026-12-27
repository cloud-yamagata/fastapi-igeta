"""
テーブル ``te_store_inventory``（倉庫在庫情報）の SQLAlchemy モデル。

列・コメントは ``te_store_inventory.sql`` の ``comment on column`` に合わせてある。
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TeStoreInventory(Base):
    """倉庫在庫情報

    Note:
        主キーは ``(product_no, unit_seq)``。
        製造NO 1 件につき梱包の数だけ行がある。
    """

    # table: te_store_inventory | 倉庫在庫情報
    __tablename__ = "te_store_inventory"

    product_no: Mapped[int] = mapped_column(Integer(), primary_key=True)  # product_no | 製造NO | PK | NOT NULL
    unit_seq: Mapped[int] = mapped_column(SmallInteger(), primary_key=True)  # unit_seq | 梱包連番 | PK | NOT NULL
    unit_weight: Mapped[Decimal] = mapped_column(Numeric(6, 2))  # unit_weight | 梱包重量 |  | NOT NULL
    work_date: Mapped[datetime.date] = mapped_column(Date())  # work_date | 作業日 |  | NOT NULL
    item_no: Mapped[int] = mapped_column(Integer())  # item_no | 仕上品NO |  | NOT NULL
    item_name: Mapped[str] = mapped_column(Text())  # item_name | 仕上品名 |  | NOT NULL
    product_name: Mapped[str | None] = mapped_column(Text(), nullable=True)  # product_name | 製造名 |  | NULL可
    product_type: Mapped[str] = mapped_column(String(1))  # product_type | 製造種別 |  | NOT NULL
    store_no: Mapped[str] = mapped_column(String(1))  # store_no | 倉庫NO |  | NOT NULL
    status: Mapped[str] = mapped_column(String(1))  # status | 状態 |  | NOT NULL
    remarks: Mapped[str | None] = mapped_column(Text(), nullable=True)  # remarks | 摘要 |  | NULL可

"""
テーブル ``te_lot_inventory``（ロット在庫情報）の SQLAlchemy モデル。

列・コメントは ``D:\\kotlin\\移行計画_ロット在庫\\30_lot_inventory.sql`` に合わせてある。

``te_store_inventory``（倉庫在庫情報）の第2工場版。
ロット 1 本を梱包に割って、1 梱包＝1 行で持つ。

仕様は ``D:\\kotlin\\第2工場ロット製造指示.txt`` の 5. を参照。
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

#: 状態：在庫あり。一覧に出て、選べる
LOT_INVENTORY_STATUS_FREE = "0"

#: 状態：使用予約。第2工場ロット製造指示で先取りされた。一覧に出さない
#:
#: 取消・変更で ``LOT_INVENTORY_STATUS_FREE`` に戻せる。
LOT_INVENTORY_STATUS_RESERVED = "2"

#: 状態：使用済。投入先ロットが在庫確定された。もう戻せない
LOT_INVENTORY_STATUS_USED = "1"


class TeLotInventory(Base):
    """ロット在庫情報

    Note:
        主キーは ``(process_type, product_no, unit_seq)``。
        製造NO は工程ごとの番号表で採番するので、**工程分類と組にして**初めて
        ロットが 1 つに決まる（``te_lot_base_new`` にも同じ組の一意制約がある）。

        どの指示が予約したかは持たない。指示側の
        ``te_lot_base_new.lot_part_info[].units`` から探す。
    """

    # table: te_lot_inventory | ロット在庫情報
    __tablename__ = "te_lot_inventory"

    process_type: Mapped[str] = mapped_column(Text(), primary_key=True)  # process_type | 工程分類 | PK | NOT NULL
    product_no: Mapped[int] = mapped_column(Integer(), primary_key=True)  # product_no | 製造NO | PK | NOT NULL
    unit_seq: Mapped[int] = mapped_column(SmallInteger(), primary_key=True)  # unit_seq | 梱包連番 | PK | NOT NULL
    unit_weight: Mapped[Decimal] = mapped_column(Numeric(6, 2))  # unit_weight | 梱包重量 |  | NOT NULL
    work_date: Mapped[datetime.date] = mapped_column(Date())  # work_date | 製造日 |  | NOT NULL
    use_no: Mapped[int] = mapped_column(Integer())  # use_no | 仕上茶NO |  | NOT NULL
    use_name: Mapped[str | None] = mapped_column(Text(), nullable=True)  # use_name | 仕上茶名 |  | NULL可
    lot_name: Mapped[str] = mapped_column(Text())  # lot_name | ロット名 |  | NOT NULL
    status: Mapped[str] = mapped_column(String(1))  # status | 状態 |  | NOT NULL
    remarks: Mapped[str | None] = mapped_column(Text(), nullable=True)  # remarks | 摘要 |  | NULL可

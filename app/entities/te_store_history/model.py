"""
テーブル ``te_store_history``（倉庫在庫移動履歴）の SQLAlchemy モデル。

列・コメントは ``D:\\kotlin\\te_store_history.sql`` の ``comment on column`` に合わせてある。

### 自動生成ではない
``app/entities`` の多くは ``scripts/gen_entities_from_tsv.py`` が DB辞書の TSV から
作っているが、このテーブルはまだ TSV に載っていないため**手で書いた**。
TSV に載せて生成し直すと、このファイルは生成物で置き換わる。
そのときに消えて困るものをここに足さないこと。

### 在庫（te_store_inventory）との関係
``te_store_inventory`` が「いま、どの梱包がどの倉庫にあるか」の**現在値**、
こちらが「いつ、どの梱包が、どこへ、なぜ動いたか」の**履歴**。
倉庫を移す処理は、必ず両方を同じトランザクションで書く
（``app/services/bulk_tea_transfer_service.py``）。
"""
from __future__ import annotations

import datetime

from sqlalchemy import Date, Integer, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TeStoreHistory(Base):
    """倉庫在庫移動履歴

    Note:
        主キーは ``history_no`` 1 列で、DB 側が ``serial``（連番）で採番する。
        そのため INSERT では ``history_no`` を渡さない。
        SQLAlchemy は列を省いて INSERT し、採番された値を読み戻す。
    """

    # table: te_store_history | 倉庫在庫移動履歴
    __tablename__ = "te_store_history"

    history_no: Mapped[int] = mapped_column(Integer(), primary_key=True, autoincrement=True)  # history_no | 履歴NO | PK | NOT NULL
    product_no: Mapped[int] = mapped_column(Integer())  # product_no | 製造NO |  | NOT NULL
    unit_seq: Mapped[int] = mapped_column(SmallInteger())  # unit_seq | 梱包連番 |  | NOT NULL
    transfer_date: Mapped[datetime.date] = mapped_column(Date())  # transfer_date | 移動日 |  | NOT NULL
    store_no: Mapped[str] = mapped_column(String(1))  # store_no | 倉庫NO |  | NOT NULL
    transfer_type: Mapped[str] = mapped_column(String(1))  # transfer_type | 移動種別 |  | NOT NULL
    reason: Mapped[str | None] = mapped_column(Text(), nullable=True)  # reason | 事由 |  | NULL可
    remarks: Mapped[str | None] = mapped_column(Text(), nullable=True)  # remarks | 摘要 |  | NULL可

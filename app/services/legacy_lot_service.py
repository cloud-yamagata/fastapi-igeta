"""``te_lot_base_new`` を、旧 ``te_lot_base`` / ``te_lot_part`` の形で返す。

登録・変更・削除・在庫確定は ``te_lot_base_new`` に書くが、
React は今も ``GET /te_lot_base/`` と ``GET /te_lot_part/`` を読んでいる。
React を直さずに済むよう、列の名前と並びを旧表のまま返す。

React が ``te_lot_base_new`` を直接読むようになったら、これは要らなくなる。
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.entities.te_lot_base.model import TeLotBase
from app.entities.te_lot_base_new.model import TeLotBaseNew

_SELECT_PARTS = """
select a.lot_no
     , cast(e ->> 'part_lot_no' as integer) as part_no
     , cast(e ->> 'use_quantity' as numeric) as use_quantity
     , e ->> 'remarks' as remarks
     , a.update_time
from te_lot_base_new a
cross join lateral jsonb_array_elements(
  case when jsonb_typeof(a.lot_part_info) = 'array' then a.lot_part_info else '[]' end) as e
where e ->> 'part_lot_no' is not null
order by a.lot_no, part_no
"""


def _cell(v: object) -> object:
    if hasattr(v, "isoformat"):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    return v


def _to_dicts(result) -> list[dict]:
    return [{k: _cell(v) for k, v in row.items()} for row in result.mappings()]


def list_lot_base(session: Session) -> list[dict]:
    """旧 ``te_lot_base`` と同じ列。ロットNO の昇順。"""
    columns = [getattr(TeLotBaseNew, c.key) for c in TeLotBase.__table__.columns]
    return _to_dicts(session.execute(select(*columns).order_by(TeLotBaseNew.lot_no)))


def list_lot_part(session: Session) -> list[dict]:
    """旧 ``te_lot_part`` と同じ列。``lot_part_info`` を 1 部品 1 行に広げる。"""
    return _to_dicts(session.execute(text(_SELECT_PARTS)))

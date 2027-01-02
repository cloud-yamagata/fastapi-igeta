"""製造指示が予約した梱包（``te_lot_inventory``）の状態を動かす。

予約した梱包は ``te_lot_base_new.lot_part_info[].units`` に残っている。
在庫の表は「どの指示が予約したか」を持たないので、必ずここから
工程分類・製造NO・梱包連番 で探す。

```
0 在庫あり ──製造指示の登録──→ 2 使用予約 ──在庫確定──→ 1 使用済
           ←──ロットの削除────
```

``units`` が無いロット（React で作ったもの、移行したもの）は梱包を予約していない。
どちらの関数も、そのロットには何もしない。

commit はしない。呼び出し側のトランザクションに乗せる。
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

_UNITS = """
  select e ->> 'process_type' as process_type
       , cast(e ->> 'product_no' as integer) as product_no
       , cast(u ->> 'unit_seq' as smallint) as unit_seq
  from te_lot_base_new a
  cross join lateral jsonb_array_elements(
    case when jsonb_typeof(a.lot_part_info) = 'array' then a.lot_part_info else '[]' end) as e
  cross join lateral jsonb_array_elements(
    case when jsonb_typeof(e -> 'units') = 'array' then e -> 'units' else '[]' end) as u
  where a.lot_no = :lot_no
"""

_COUNT = f"select count(*) from ({_UNITS}) as k"

_UPDATE = f"""
update te_lot_inventory i
set status = :status
from ({_UNITS}) as k
where i.process_type = k.process_type
  and i.product_no = k.product_no
  and i.unit_seq = k.unit_seq
  and i.status = '2'
"""


def has_units(info: object | None) -> bool:
    """使用部品に梱包の指定があるか（＝アプリの製造指示で作ったロットか）。"""
    return isinstance(info, list) and any(isinstance(e, dict) and e.get("units") for e in info)


def use_reserved_units(session: Session, lot_no: int) -> int:
    """在庫確定。予約(2) → 使用済(1)。戻り値は動かした本数。

    予約のはずの梱包が予約になっていなければ 409。
    黙って進めると、使ったのに在庫に残る梱包ができてしまう。
    """
    expected = int(session.execute(text(_COUNT), {"lot_no": lot_no}).scalar() or 0)
    moved = session.execute(text(_UPDATE), {"lot_no": lot_no, "status": "1"}).rowcount
    if moved != expected:
        raise HTTPException(
            status_code=409,
            detail=f"使用部品の梱包 {expected} 本のうち {expected - moved} 本が使用予約になっていません",
        )
    return moved


def release_reserved_units(session: Session, lot_no: int) -> int:
    """指示の削除。予約(2) → 在庫あり(0)。使用済(1)の梱包は戻さない。"""
    return session.execute(text(_UPDATE), {"lot_no": lot_no, "status": "0"}).rowcount

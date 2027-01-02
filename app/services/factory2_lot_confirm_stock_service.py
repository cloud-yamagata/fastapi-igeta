"""第二工場ロット在庫確定（WPF CroudeTea Repository.StoreRegist / StoreRegistfa3 相当）。

同一トランザクションで:
  1. te_store_transfer_fa2 入庫（ロット本体）
  2. te_store_transfer_fa2 出庫（使用部品）
  3. te_lot_base_new.lot_status = '3'
  4. process_type='05' のとき第3工場連携:
       te_lot / te_blend_lot_base / te_store_transfer
  5. te_lot_inventory にこのロットの梱包を作る（状態 0:在庫あり）
  6. te_lot_inventory のこのロットが予約した梱包を 2(使用予約) → 1(使用済)
     予約した梱包は lot_part_info[].units の 工程分類・製造NO・梱包連番 で探す

### 読み書きする表を te_lot_base_new に変えてある
使用部品は ``te_lot_part``（表）ではなく
``te_lot_base_new.lot_part_info``（jsonb）から読む（仕様 1-2 ⑩ / 1-4 ⑲）。

### 5. と 6. がここにある理由
``te_lot_inventory`` に**行を作るのは在庫確定のとき**と決まっている（仕様 1-3 ⑪）。
確定したロットだけが次の工程の在庫になる。
同じ操作で、このロットが使った梱包を使用済に変える（仕様 1-3 ⑫）。
予約(2)の間は取消で 0 に戻せるが、ここを通ったあとは戻せない。
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.entities.te_lot_base_new.model import TeLotBaseNew
from app.services.lot_inventory_reservation import use_reserved_units

LOT_STATUS_COMPLETE = "2"
LOT_STATUS_CONFIRMED = "3"

_INSERT_FA2_IN = """
insert into te_store_transfer_fa2
(
 transfer_date
,lot_no
,process_type
,product_no
,lot_name
,transfer_type
,result_type
,lot_type
,reason
,unit_weight
,unit_number
,fraction_weight
,fraction_number
,transfer_quantity
,unit_type
,remarks
,update_time
)
select
 a.work_date as transfer_date
,a.lot_no
,a.process_type
,a.product_no
,a.lot_name
,'1' as transfer_type
,'1' as result_type
,'2' as lot_type
,case a.process_type
  when '02' then '荒茶配合'
  when '03' then '仕上製造'
  when '04' then '火入製造'
  when '05' then '仕上茶配合'
  else ''
end as reason
,a.unit_weight
,a.unit_number
,a.fraction_weight
,a.fraction_number
,a.unit_weight * a.unit_number + coalesce(a.fraction_weight, 0) * coalesce(a.fraction_number, 0) as transfer_quantity
,'Kg'
,a.remarks
,current_timestamp as update_time
from te_lot_base_new a
where a.lot_no = :lot_no
"""

_INSERT_FA2_PARTS_OUT = """
insert into te_store_transfer_fa2
(
 transfer_date
,lot_no
,process_type
,product_no
,lot_name
,transfer_type
,result_type
,lot_type
,reason
,unit_weight
,unit_number
,fraction_weight
,fraction_number
,transfer_quantity
,unit_type
,remarks
,update_time
)
select
 a.work_date as transfer_date
,cast(e ->> 'part_lot_no' as integer) as lot_no
,c.process_type
,c.product_no
,c.lot_name
,'2' as transfer_type
,'2' as result_type
,'2' as lot_type
,case c.process_type
  when '01' then '荒茶原料使用'
  when '02' then '荒茶配合使用'
  when '03' then '仕上品使用'
  when '04' then '火入品使用'
  when '05' then '仕上茶使用'
  else ''
end as reason
,0 as unit_weight
,0 as unit_number
,0 as fraction_weight
,0 as fraction_number
,cast(e ->> 'use_quantity' as numeric) as transfer_quantity
,'Kg' as unit_type
,e ->> 'remarks' as remarks
,current_timestamp as update_time
from te_lot_base_new a
cross join jsonb_array_elements(a.lot_part_info) as e
inner join vi_lot_material c
  on c.lot_no = cast(e ->> 'part_lot_no' as integer)
where a.lot_no = :lot_no
  and a.lot_part_info is not null
"""

#: このロットの梱包を ``te_lot_inventory`` に作る（状態 0:在庫あり）。
#:
#: 梱包連番は 1 〜 梱包数 が梱包、その後ろが端数（仕様 5.）。
#: 端数かどうかを表す列は持たない。重量が違うので見分けられる。
_INSERT_LOT_INVENTORY = """
insert into te_lot_inventory
(
 process_type
,product_no
,unit_seq
,unit_weight
,work_date
,use_no
,use_name
,lot_name
,status
)
select
 a.process_type
,a.product_no
,cast(g.unit_seq as smallint)
,g.unit_weight
,a.work_date
,coalesce(u.use_no, a.product_no) as use_no
,u.use_name
,a.lot_name
,'0' as status
from te_lot_base_new a
left join te_lot_use_item u on u.lot_no = a.lot_no
cross join lateral (
  select i as unit_seq, a.unit_weight
  from generate_series(1, a.unit_number) as i
  union all
  select a.unit_number + i, a.fraction_weight
  from generate_series(1, a.fraction_number) as i
) as g
where a.lot_no = :lot_no
  and g.unit_weight > 0
"""

_UPDATE_LOT_STATUS = """
update te_lot_base_new
set lot_status = :lot_status
where lot_no = :lot_no
"""

_INSERT_TE_LOT_FA3 = """
insert into te_lot
(
 product_no
,work_date
,process_type
,process_name
,lot_name
,lot_description
)
select
 a.product_no
,a.work_date
,'05' as process_type
,'通常品生産' as process_name
,to_char(a.lot_no,'FM00000')
,b.use_name as lot_description
from te_lot_base_new a
inner join te_lot_use_item b on a.lot_no = b.lot_no
where a.lot_no = :lot_no
"""

_INSERT_BLEND_LOT_BASE_FA3 = """
insert into te_blend_lot_base
select
 product_no
,organic_class
,2
,b.use_no as item_no
,work_date
,b.use_name as product_name
,b.make_year
,b.count
,unit_weight
,unit_number
,coalesce(fraction_weight, 0)
,0 as fraction_number
,remarks
from te_lot_base_new a
inner join te_lot_use_item b on a.lot_no = b.lot_no
where a.lot_no = :lot_no
"""

_INSERT_STORE_TRANSFER_FA3 = """
insert into te_store_transfer
(
 transfer_date
,item_no
,product_no
,lot_no
,transfer_type
,result_type
,reason
,lot_type
,store_no
,store_party_name
,unit_weight
,unit_number
,fraction_weight
,fraction_number
,transfer_quantity
,unit_type
,remarks
)
select
 a.transfer_date
,b.use_no as item_no
,a.product_no
,cast(a.lot_no as text)
,a.transfer_type
,a.result_type
,'通常品生産' as reason
,a.lot_type
,2 as store_no
,'井ケ田第二工場' as store_party_name
,0 as unit_weight
,0 as unit_number
,0 as fraction_weight
,0 as fraction_number
,a.transfer_quantity
,a.unit_type
,a.remarks
from te_store_transfer_fa2 a
inner join te_lot_use_item b on a.lot_no = b.lot_no
where a.lot_no = :lot_no
  and a.process_type = '05'
  and a.transfer_type = '1'
  and a.result_type = '1'
  and a.lot_type = '2'
"""


def confirm_factory2_lot_stock(session: Session, lot_no: int) -> tuple[int, str]:
    """在庫確定。戻り値: (lot_no, process_type)。"""
    base = session.get(TeLotBaseNew, lot_no)
    if base is None:
        raise HTTPException(status_code=404, detail="Lot not found")

    current_status = (base.lot_status or "").strip()
    if current_status == LOT_STATUS_CONFIRMED:
        raise HTTPException(status_code=400, detail="Lot is already confirmed")
    if current_status != LOT_STATUS_COMPLETE:
        raise HTTPException(status_code=400, detail="Lot status must be complete (2)")

    process_type = (base.process_type or "").strip()
    if process_type.isdigit():
        process_type = process_type.zfill(2)

    params = {"lot_no": lot_no, "lot_status": LOT_STATUS_CONFIRMED}

    try:
        session.execute(text(_INSERT_FA2_IN), params)
        session.execute(text(_INSERT_FA2_PARTS_OUT), params)
        session.execute(text(_UPDATE_LOT_STATUS), params)

        # 5. このロットの梱包が次の工程の在庫になる
        session.execute(text(_INSERT_LOT_INVENTORY), params)
        # 6. このロットが予約していた梱包を使用済にする
        use_reserved_units(session, lot_no)

        if process_type == "05":
            session.execute(text(_INSERT_TE_LOT_FA3), params)
            session.execute(text(_INSERT_BLEND_LOT_BASE_FA3), params)
            session.execute(text(_INSERT_STORE_TRANSFER_FA3), params)

        session.commit()
        return lot_no, process_type
    except HTTPException:
        session.rollback()
        raise
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=str(exc)) from exc

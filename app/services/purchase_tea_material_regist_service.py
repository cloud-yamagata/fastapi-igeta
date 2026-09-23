"""仕入実績の原料登録（WPF PurchaseTtransfer StoreRepository.MaterialRegist 相当）。

同一トランザクションで:
  1. te_material INSERT
  2. te_material_material_no_seq の currval
  3. te_store_transfer_fa2 INSERT（荒茶原料登録）
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.entities.te_material.model import TeMaterial
from app.entities.te_purchase_tea.model import TePurchaseTea
from app.entities.te_purchase_transfer.model import TePurchaseTransfer

_INSERT_MATERIAL_SQL = """
insert into te_material
(
 year
,purchase
,purchase_no
,purchase_date
,variety
,tea_life
,organic_class
,tea_type
,tea_rank
,field_no
,producer
,cost
,material_name
,unit_weight
,unit_number
,fraction_weight
,fraction_number
,remarks
,update_time
)
values
(
 :year
,:purchase
,:purchase_no
,:purchase_date
,:variety
,:tea_life
,:organic_class
,:tea_type
,:tea_rank
,:field_no
,:producer
,:cost
,:material_name
,:unit_weight
,:unit_number
,:fraction_weight
,:fraction_number
,:remarks
,current_timestamp
)
"""

_CURRVAL_MATERIAL_SQL = "select currval('te_material_material_no_seq')"

_INSERT_TRANSFER_FA2_SQL = """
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
values
(
 :transfer_date
,:lot_no
,:process_type
,:product_no
,:lot_name
,:transfer_type
,:result_type
,:lot_type
,:reason
,:unit_weight
,:unit_number
,:fraction_weight
,:fraction_number
,:transfer_quantity
,:unit_type
,:remarks
,current_timestamp
)
"""

_PURCHASE_ABBREV = {
    "岡村製茶": "岡",
    "三州製茶": "三",
    "池田製茶": "池",
    "沢田園": "沢",
    "堀口園": "堀",
}


def _organic_class(grade: str | None) -> str:
    if grade == "有機":
        return "A"
    if grade == "無農薬":
        return "B"
    if grade == "一般":
        return "C"
    return ""


def _material_name(tea: TePurchaseTea) -> str:
    purchase = tea.purchase or ""
    grade = tea.grade or ""
    tea_type = tea.tea_type or ""
    tea_rank = tea.tea_rank or ""
    name = f"({tea.year})"
    name += _PURCHASE_ABBREV.get(purchase, "")
    name += tea.bid_no or ""
    name += tea.producer or ""
    name += tea.tea_life or ""
    name += "" if grade == "一般" else grade
    name += tea.variety or ""
    name += "" if tea_type == "煎茶" else tea_type
    name += "" if tea_rank == "本茶" else tea_rank
    return name


def material_regist(session: Session, *, year: int, purchase: str, bid_no: str) -> int:
    tea = session.scalars(
        select(TePurchaseTea).where(
            (TePurchaseTea.year == year)
            & (TePurchaseTea.purchase == purchase)
            & (TePurchaseTea.bid_no == bid_no)
        )
    ).first()
    if tea is None:
        raise HTTPException(status_code=404, detail="未登録の仕入実績です")

    existing = session.scalars(
        select(TeMaterial).where(
            (TeMaterial.year == year)
            & (TeMaterial.purchase == purchase)
            & (TeMaterial.purchase_no == bid_no)
        )
    ).first()
    if existing is not None:
        raise HTTPException(status_code=409, detail="既に原料登録済みです")

    transfer = session.scalars(
        select(TePurchaseTransfer).where(
            (TePurchaseTransfer.year == year)
            & (TePurchaseTransfer.purchase == purchase)
            & (TePurchaseTransfer.bid_no == bid_no)
            & (TePurchaseTransfer.result_type == "1")
        )
    ).first()
    if transfer is None:
        raise HTTPException(status_code=400, detail="工場受入の振分がありません")

    unit_number = int(transfer.unit_number or 0)
    fraction_number = int(transfer.fraction_number or 0)
    unit_weight = Decimal("0") if unit_number == 0 else Decimal(str(transfer.unit_weight or 0))
    fraction_weight = Decimal("0") if fraction_number == 0 else Decimal(str(transfer.fraction_weight or 0))
    transfer_quantity = unit_weight * unit_number + fraction_weight * fraction_number
    material_name = _material_name(tea)
    transfer_dt = transfer.transfer_date
    if isinstance(transfer_dt, datetime):
        transfer_datetime = transfer_dt
    else:
        transfer_datetime = datetime.combine(transfer_dt, datetime.min.time())

    try:
        session.execute(
            text(_INSERT_MATERIAL_SQL),
            {
                "year": tea.year,
                "purchase": tea.purchase,
                "purchase_no": tea.bid_no,
                "purchase_date": tea.purchase_date,
                "variety": tea.variety,
                "tea_life": tea.tea_life,
                "organic_class": _organic_class(tea.grade),
                "tea_type": tea.tea_type,
                "tea_rank": tea.tea_rank,
                "field_no": tea.field_no,
                "producer": tea.producer,
                "cost": tea.cost or 0,
                "material_name": material_name,
                "unit_weight": unit_weight,
                "unit_number": unit_number,
                "fraction_weight": fraction_weight,
                "fraction_number": fraction_number,
                "remarks": tea.remarks,
            },
        )

        serial_no = session.execute(text(_CURRVAL_MATERIAL_SQL)).scalar()
        if serial_no is None or int(serial_no) <= 0:
            raise HTTPException(status_code=500, detail="原料NOの採番に失敗しました")
        serial_no = int(serial_no)

        session.execute(
            text(_INSERT_TRANSFER_FA2_SQL),
            {
                "transfer_date": transfer_datetime,
                "lot_no": serial_no,
                "process_type": "01",
                "product_no": serial_no,
                "lot_name": material_name,
                "transfer_type": "1",
                "result_type": "1",
                "lot_type": "1",
                "reason": "荒茶原料登録",
                "unit_weight": unit_weight,
                "unit_number": unit_number,
                "fraction_weight": fraction_weight,
                "fraction_number": fraction_number,
                "transfer_quantity": transfer_quantity,
                "unit_type": "Kg",
                "remarks": "",
            },
        )
        session.commit()
        return serial_no
    except HTTPException:
        session.rollback()
        raise
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=str(exc)) from exc

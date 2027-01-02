"""第二工場ロット製造登録：登録・変更・削除の DB 更新（1 トランザクション）。

登録時:
  製造No … 工程別番号表（bulk_no 等）を PK 省略 INSERT → DB シーケンス
  ロットNo … te_lot_base_new を lot_no 省略 INSERT → DB シーケンス
  te_lot_categorys_common … 同一 lot_no で INSERT

### 2026-12-31 書き先を te_lot_base_new に変えた
使用部品は ``te_lot_part``（表）をやめ、
``te_lot_base_new.lot_part_info``（jsonb）に入れる（仕様 1-2 ⑩ / 1-4 ⑲）。
``te_lot_base`` / ``te_lot_part`` は過去データの置き場として残すだけで、更新しない。

React が読む ``GET /te_lot_base/`` と ``GET /te_lot_part/`` も
``te_lot_base_new`` から同じ形で返す（``legacy_lot_service``）ので、
React を直さなくても、ここで書いた内容が一覧に出る。

### 梱包を選んだロット（アプリの製造指示）の扱い
使用部品に ``units`` があるロットは、その梱包を予約している。
React は梱包を知らないので、**使用部品を変える更新は 409 で断る**。
使用部品が同じなら、ほかの項目だけを更新して ``units`` は残す。
削除したときは、予約していた梱包を在庫に戻す。

### 使用部品の JSON
形は第2工場ロット製造指示（``factory2_lot_product_service``）と同じ。
この画面は梱包を選ばないので ``units`` は入らない。
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import delete, text
from sqlalchemy.orm import Session

from app.entities.blend_no.model import BlendNo
from app.entities.bulk_no.model import BulkNo
from app.entities.finish_no.model import FinishNo
from app.entities.firepan_no.model import FirepanNo
from app.entities.te_lot_base_new.model import TeLotBaseNew
from app.entities.te_lot_categorys_common.model import TeLotCategorysCommon
from app.entities.te_lot_use_item.model import TeLotUseItem
from app.services.lot_inventory_reservation import has_units, release_reserved_units
from app.schemas.factory2_lot_manufacture import (
    Factory2LotBaseFieldsPayload,
    Factory2LotCategoryFieldsPayload,
    Factory2LotCreateRequest,
    Factory2LotDeleteRequest,
    Factory2LotUpdateRequest,
)

PROCESS_TYPE_PRODUCT_NO_TABLE: dict[str, type] = {
    "02": BulkNo,
    "03": FinishNo,
    "04": FirepanNo,
    "05": BlendNo,
}

LOT_STATUS_ACTIVE = "1"
LOT_STATUS_COMPLETE = "2"
LOT_STATUS_CONFIRMED = "3"
GRADE_PROCESS_TYPES = frozenset({"02", "05"})


def _parse_work_date(text: str) -> date:
    t = text.strip()
    if not t:
        raise HTTPException(status_code=400, detail="work_date is required")
    if len(t) >= 10 and t[4] == "-":
        y, m, d = t[:10].split("-")
        return date(int(y), int(m), int(d))
    raise HTTPException(status_code=400, detail="Invalid work_date format")


def _resolve_use_no(session: Session, lot_no: int) -> int:
    use_row = session.get(TeLotUseItem, lot_no)
    if use_row is not None:
        return int(use_row.use_no)
    base = session.get(TeLotBaseNew, lot_no)
    if base is not None:
        return int(base.product_no)
    return lot_no


def _child_lot_nos_from_parts(session: Session, parent_lot_no: int) -> set[int]:
    """使用部品の子ロットNO を ``lot_part_info``（jsonb）から読む。

    以前は ``te_lot_part`` を引いていた。表をやめたので JSON から取る。
    """
    base = session.get(TeLotBaseNew, parent_lot_no)
    return _child_lot_nos_from_info(base.lot_part_info if base is not None else None)


def _child_lot_nos_from_info(info: object | None) -> set[int]:
    """``lot_part_info`` の配列から子ロットNO を拾う。純粋な関数。

    形がおかしい要素（辞書でない・番号が数値でない）は**黙って飛ばす**。
    古いデータが混ざっていても、変更・削除ができなくなっては困るため。
    """
    if not isinstance(info, list):
        return set()
    found: set[int] = set()
    for entry in info:
        if not isinstance(entry, dict):
            continue
        value = entry.get("part_lot_no")
        try:
            found.add(int(value))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
    return found


def _lot_part_info_from_rows(rows: list) -> list[dict] | None:
    """送られてきた使用部品の行を ``lot_part_info`` の形にする。

    この画面は梱包を選ばないので ``units`` は入らない
    （投入量を手で打つため。第2工場ロット製造指示との違い）。
    値が無いキーは入れない。
    """
    info: list[dict] = []
    for row in rows:
        entry: dict = {"part_lot_no": int(row.part_no)}
        if row.part_name:
            entry["lot_name"] = row.part_name
        if row.make_year:
            entry["make_year"] = row.make_year
        if row.count:
            entry["count"] = row.count
        if row.use_quantity is not None:
            entry["use_quantity"] = float(row.use_quantity)
        if row.remarks:
            entry["remarks"] = row.remarks
        info.append(entry)
    return info or None


def _part_quantities(pairs: list[tuple[object, object]]) -> dict[int, float]:
    totals: dict[int, float] = {}
    for part_no, quantity in pairs:
        key = int(part_no)  # type: ignore[call-overload]
        totals[key] = totals.get(key, 0.0) + float(quantity or 0)  # type: ignore[arg-type]
    return totals


def _reject_if_parts_changed(info: list[dict], rows: list) -> None:
    """梱包を選んだロットの使用部品が変わっていたら 409。

    React は使用量を小数 1 桁に丸めて送ってくるので、0.05Kg までの差は
    同じとみなす（梱包重量は小数 2 桁まである）。
    """
    before = _part_quantities([(e["part_lot_no"], e.get("use_quantity")) for e in info])
    after = _part_quantities([(r.part_no, r.use_quantity) for r in rows])
    same = before.keys() == after.keys() and all(
        abs(before[k] - after[k]) < 0.051 for k in before
    )
    if not same:
        raise HTTPException(
            status_code=409,
            detail=(
                "このロットはアプリで梱包を選んで登録されているため、"
                "使用部品はこの画面から変更できません。"
                "変えるときは、ロットを削除してアプリから登録し直してください"
            ),
        )


def _delete_use_items_for_lot_nos(session: Session, lot_nos: set[int]) -> None:
    if not lot_nos:
        return
    session.execute(delete(TeLotUseItem).where(TeLotUseItem.lot_no.in_(lot_nos)))


def _normalize_process_type(code: str) -> str:
    c = code.strip()
    if c.isdigit():
        return c.zfill(2)
    return c


def _insert_product_no(session: Session, process_type: str) -> int:
    """工程別番号表へ INSERT し、DB シーケンスで採番した serial_no（製造No）を返す。"""
    normalized = _normalize_process_type(process_type)
    model_cls = PROCESS_TYPE_PRODUCT_NO_TABLE.get(normalized)
    if model_cls is None:
        raise HTTPException(status_code=400, detail=f"Unsupported process_type: {process_type}")

    row = model_cls(create_date=datetime.now())
    session.add(row)
    session.flush()
    if row.serial_no is None:
        session.refresh(row)
    if row.serial_no is None:
        raise HTTPException(status_code=500, detail="Failed to allocate product_no from DB sequence")
    return int(row.serial_no)


def _apply_category_fields(
    category: TeLotCategorysCommon,
    cf: Factory2LotCategoryFieldsPayload,
    *,
    now: datetime,
) -> None:
    category.temperature = cf.temperature
    category.humidity = cf.humidity
    category.work_start_hh = cf.work_start_hh
    category.work_start_mm = cf.work_start_mm
    category.work_end_hh = cf.work_end_hh
    category.work_end_mm = cf.work_end_mm
    category.work_before_cleaning_start_hh = cf.work_before_cleaning_start_hh
    category.work_before_cleaning_start_mm = cf.work_before_cleaning_start_mm
    category.work_before_cleaning_end_hh = cf.work_before_cleaning_end_hh
    category.work_before_cleaning_end_mm = cf.work_before_cleaning_end_mm
    category.work_end_cleaning_start_hh = cf.work_end_cleaning_start_hh
    category.work_end_cleaning_start_mm = cf.work_end_cleaning_start_mm
    category.work_end_cleaning_end_hh = cf.work_end_cleaning_end_hh
    category.work_end_cleaning_end_mm = cf.work_end_cleaning_end_mm
    category.work_before_cleaning_chk = cf.work_before_cleaning_chk
    category.work_after_cleaning_chk = cf.work_after_cleaning_chk
    category.device_chk = cf.device_chk
    category.operation_chk = cf.operation_chk
    category.rest_chk = cf.rest_chk
    category.magnet_cleaning_chk = cf.magnet_cleaning_chk
    category.use_device_unit1_chk = cf.use_device_unit1_chk
    category.use_device_unit2_chk = cf.use_device_unit2_chk
    category.use_device_unit3_chk = cf.use_device_unit3_chk
    category.packing_case1_chk = cf.packing_case1_chk
    category.packing_case2_chk = cf.packing_case2_chk
    category.update_time = now


def _insert_category(
    session: Session,
    lot_no: int,
    cf: Factory2LotCategoryFieldsPayload,
    *,
    now: datetime,
) -> None:
    category = TeLotCategorysCommon(lot_no=lot_no)
    _apply_category_fields(category, cf, now=now)
    session.add(category)


def _delete_category_for_lot(session: Session, lot_no: int) -> None:
    session.execute(delete(TeLotCategorysCommon).where(TeLotCategorysCommon.lot_no == lot_no))


def _upsert_child_use_item(
    session: Session,
    child_lot_no: int,
    *,
    part_name: str | None,
    make_year: str | None,
    count: str | None,
) -> None:
    """使用部品の子ロット：既存行は更新、未登録のみ INSERT（PK 衝突回避）。"""
    existing = session.get(TeLotUseItem, child_lot_no)
    if existing is not None:
        existing.use_name = part_name
        existing.make_year = make_year
        existing.count = count
        return
    session.add(
        TeLotUseItem(
            lot_no=child_lot_no,
            use_no=_resolve_use_no(session, child_lot_no),
            use_name=part_name,
            make_year=make_year,
            count=count,
        )
    )


def _product_quantity(bf: Factory2LotBaseFieldsPayload) -> Decimal:
    """WPF product_quantity = unit_weight*unit_number + fraction_weight*fraction_number"""
    uw = Decimal(str(bf.unit_weight or 0))
    un = Decimal(str(bf.unit_number or 0))
    fw = Decimal(str(bf.fraction_weight or 0))
    fn = Decimal(str(bf.fraction_number or 0))
    return uw * un + fw * fn


def _lot_status_from_quantity(quantity: Decimal) -> str:
    """数量 > 0 なら完了(2)、0 なら仕掛(1)。WPF Regist/Update 相当。"""
    return LOT_STATUS_COMPLETE if quantity > 0 else LOT_STATUS_ACTIVE


def _should_allocate_grade(process_type: str, organic: str) -> bool:
    return process_type in GRADE_PROCESS_TYPES and organic == "A"


def _insert_grade(session: Session, lot_no: int) -> int:
    """格付NO採番（WPF: insert into te_grade (lot_no) values(:lot_no)）。"""
    row = session.execute(
        text("insert into te_grade (lot_no) values (:lot_no) returning grade_no"),
        {"lot_no": lot_no},
    ).one()
    grade_no = int(row[0])
    if grade_no <= 0:
        raise HTTPException(status_code=500, detail="Failed to allocate grade_no from DB sequence")
    return grade_no


def create_factory2_lot(session: Session, payload: Factory2LotCreateRequest) -> tuple[int, int, int | None]:
    process_type = _normalize_process_type(payload.process_type)
    if process_type not in PROCESS_TYPE_PRODUCT_NO_TABLE:
        raise HTTPException(status_code=400, detail=f"Unsupported process_type: {payload.process_type}")

    bf = payload.base_fields
    organic = (payload.organic_class or "C").strip().upper()[:1] or "C"
    lot_status = _lot_status_from_quantity(_product_quantity(bf))
    now = datetime.now()
    grade_no: int | None = None

    try:
        product_no = _insert_product_no(session, process_type)

        base = TeLotBaseNew(
            process_type=process_type,
            product_no=product_no,
            lot_status=lot_status,
            lot_name=bf.lot_name,
            work_date=_parse_work_date(bf.work_date),
            organic_class=organic,
            unit_weight=Decimal(str(bf.unit_weight)),
            unit_number=int(bf.unit_number),
            fraction_weight=Decimal(str(bf.fraction_weight)) if bf.fraction_weight is not None else None,
            fraction_number=int(bf.fraction_number) if bf.fraction_number is not None else None,
            remarks=bf.remarks,
            update_time=now,
            lot_part_info=_lot_part_info_from_rows(list(payload.part_rows)),
        )
        session.add(base)
        session.flush()
        if base.lot_no is None:
            session.refresh(base)
        if base.lot_no is None:
            raise HTTPException(status_code=500, detail="Failed to allocate lot_no from DB sequence")
        lot_no = int(base.lot_no)

        session.add(
            TeLotUseItem(
                lot_no=lot_no,
                use_no=int(bf.use_no) if bf.use_no is not None else product_no,
                use_name=bf.use_name or None,
                make_year=bf.make_year or None,
                count=bf.count or None,
            )
        )

        # 使用部品は lot_part_info に入れたので、別の表には書かない。
        # 子ロットの素性（名前・年度・回数）は従来どおり te_lot_use_item にも残す。
        # React の既存画面がこちらを読んでいるため
        for row in payload.part_rows:
            _upsert_child_use_item(
                session,
                int(row.lot_no),
                part_name=row.part_name,
                make_year=row.make_year,
                count=row.count,
            )

        _insert_category(session, lot_no, payload.category_fields, now=now)

        if _should_allocate_grade(process_type, organic):
            grade_no = _insert_grade(session, lot_no)

        session.commit()
        return lot_no, product_no, grade_no
    except HTTPException:
        session.rollback()
        raise
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def update_factory2_lot(session: Session, payload: Factory2LotUpdateRequest) -> int:
    lot_no = payload.parent_lot_no
    base = session.get(TeLotBaseNew, lot_no)
    if base is None:
        raise HTTPException(status_code=404, detail="Lot not found")

    current_status = (base.lot_status or "").strip()
    if current_status == LOT_STATUS_CONFIRMED:
        raise HTTPException(status_code=400, detail="Confirmed lot cannot be updated")

    bf = payload.base_fields
    cf = payload.category_fields
    organic = (payload.organic_class or "C").strip().upper()[:1] or "C"
    now = datetime.now()

    try:
        base.organic_class = organic
        base.lot_name = bf.lot_name
        base.work_date = _parse_work_date(bf.work_date)
        base.unit_weight = Decimal(str(bf.unit_weight))
        base.unit_number = int(bf.unit_number)
        base.fraction_weight = Decimal(str(bf.fraction_weight)) if bf.fraction_weight is not None else None
        base.fraction_number = int(bf.fraction_number) if bf.fraction_number is not None else None
        base.remarks = bf.remarks
        base.lot_status = _lot_status_from_quantity(_product_quantity(bf))
        base.update_time = now

        category = session.get(TeLotCategorysCommon, lot_no)
        if category is None:
            category = TeLotCategorysCommon(lot_no=lot_no)
            session.add(category)
        _apply_category_fields(category, cf, now=now)

        if has_units(base.lot_part_info):
            # 梱包を選んだロット。使用部品も、子ロットの te_lot_use_item も触らない
            _reject_if_parts_changed(base.lot_part_info, list(payload.part_rows))
            use_item = session.get(TeLotUseItem, lot_no)
            if use_item is None:
                use_item = TeLotUseItem(lot_no=lot_no, use_no=int(base.product_no))
                session.add(use_item)
            if bf.use_no is not None:
                use_item.use_no = int(bf.use_no)
            use_item.use_name = bf.use_name or None
            use_item.make_year = bf.make_year or None
            use_item.count = bf.count or None
            session.commit()
            return lot_no

        # 入れ替える前の子ロットを控えてから、使用部品を丸ごと差し替える
        child_lot_nos = _child_lot_nos_from_parts(session, lot_no)
        use_delete_lot_nos = {lot_no, *child_lot_nos}

        base.lot_part_info = _lot_part_info_from_rows(list(payload.part_rows))
        _delete_use_items_for_lot_nos(session, use_delete_lot_nos)

        parent_use_no = int(bf.use_no) if bf.use_no is not None else _resolve_use_no(session, lot_no)
        session.add(
            TeLotUseItem(
                lot_no=lot_no,
                use_no=parent_use_no,
                use_name=bf.use_name or None,
                make_year=bf.make_year or None,
                count=bf.count or None,
            )
        )

        for row in payload.part_rows:
            child_lot_no = int(row.lot_no)
            session.add(
                TeLotUseItem(
                    lot_no=child_lot_no,
                    use_no=_resolve_use_no(session, child_lot_no),
                    use_name=row.part_name,
                    make_year=row.make_year,
                    count=row.count,
                )
            )

        session.commit()
        return lot_no
    except HTTPException:
        session.rollback()
        raise
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def delete_factory2_lot(session: Session, payload: Factory2LotDeleteRequest) -> int:
    lot_no = payload.lot_no
    base = session.get(TeLotBaseNew, lot_no)
    if base is None:
        raise HTTPException(status_code=404, detail="Lot not found")

    try:
        if has_units(base.lot_part_info):
            # 梱包を選んだロット。予約を在庫に戻す。子ロットの te_lot_use_item は
            # この指示が作ったものではないので消さない
            release_reserved_units(session, lot_no)
            use_delete_lot_nos = {lot_no}
        else:
            use_delete_lot_nos = {lot_no, *_child_lot_nos_from_parts(session, lot_no)}

        # 使用部品は lot_part_info にあるので、ロットの行と一緒に消える
        _delete_use_items_for_lot_nos(session, use_delete_lot_nos)
        _delete_category_for_lot(session, lot_no)
        session.delete(base)
        session.commit()
        return lot_no
    except HTTPException:
        session.rollback()
        raise
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=str(exc)) from exc

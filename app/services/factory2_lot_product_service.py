"""第2工場ロット製造指示の登録（1 トランザクション）。

仕様は ``D:\\kotlin\\第2工場ロット製造指示.txt`` の 7.〜9.。

### 1 回の登録で書くもの
```
① 工程別番号表（bulk_no / finish_no / firepan_no / blend_no）に 1 行 → 製造NO
② te_lot_base_new に 1 行 → ロットNO（使用部品は lot_part_info に入れる）
③ te_lot_use_item に親ロット 1 行
④ te_lot_categorys_common に 1 行
⑤ te_lot_inventory の使った梱包を 0（在庫あり）→ 2（使用予約）
   どの梱包を予約したかは ② の lot_part_info[].units に残る
⑥ 有機区分 A かつ工程 02/05 なら te_grade に 1 行 → 格付NO
```
どれか 1 つでも失敗したら何も書かない。

### te_lot_base / te_lot_part に書かない
登録先は ``te_lot_base_new`` だけ（仕様 1-4 ⑲）。
旧 2 表は過去データの置き場として残すだけで、更新されない。

### 子ロットぶんの te_lot_use_item を作らない
子ロットの ``make_year`` / ``count`` は ``lot_part_info`` に入る
（仕様 1-3 ⑬）。二重持ちにしない。

### 在庫に行を足さない
``te_lot_inventory`` に**行を作るのは React 側の「在庫確定」のとき**（仕様 1-3 ⑪）。
この画面は作る前の指示なので、梱包の数も重量もまだ決まっていない。
ここでやるのは既にある梱包の予約だけ。
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select, text, tuple_
from sqlalchemy.orm import Session

from app.entities.blend_no.model import BlendNo
from app.entities.bulk_no.model import BulkNo
from app.entities.finish_no.model import FinishNo
from app.entities.firepan_no.model import FirepanNo
from app.entities.te_lot_base_new.model import TeLotBaseNew
from app.entities.te_lot_categorys_common.model import TeLotCategorysCommon
from app.entities.te_lot_inventory.model import (
    LOT_INVENTORY_STATUS_FREE,
    LOT_INVENTORY_STATUS_RESERVED,
    TeLotInventory,
)
from app.entities.te_lot_use_item.model import TeLotUseItem
from app.entities.te_material.model import TeMaterial
from app.entities.tr_item.model import TrItem
from app.schemas.factory2_lot_product import (
    ORGANIC_CLASSES,
    PROCESS_TYPE_NAMES,
    Factory2LotProductRequest,
    Factory2LotProductResponse,
    Factory2LotUsedPart,
)

#: 工程分類 → 製造NO を採番する番号表。
#:
#: **この対応はここと ``factory2_lot_manufacture_service`` の 2 か所にある。**
#: 片方だけ直すと番号が別の表から出てしまうので、増やすときは両方直す。
PROCESS_TYPE_PRODUCT_NO_TABLE: dict[str, type] = {
    "02": BulkNo,
    "03": FinishNo,
    "04": FirepanNo,
    "05": BlendNo,
}

#: ロット状態：仕掛。製造数が 0 なのでこの値になる（仕様 6.）。
LOT_STATUS_ACTIVE = "1"

#: 格付NO を採番する工程。有機区分 A と組み合わせたときだけ。
GRADE_PROCESS_TYPES = frozenset({"02", "05"})


def normalize_process_type(code: str) -> str:
    """``5`` のように来ても ``05`` に揃える。"""
    c = (code or "").strip()
    if c.isdigit():
        return c.zfill(2)
    return c


#: 梱包 1 本の鍵（工程分類, 製造NO, 梱包連番）
UnitKey = tuple[str, int, int]

#: ロットの鍵（工程分類, 製造NO）
LotKey = tuple[str, int]

#: 荒茶原料。ロットの表ではなく ``te_material`` にある
MATERIAL_PROCESS_TYPE = "01"


def _unit_key(row: TeLotInventory) -> UnitKey:
    return ((row.process_type or "").strip(), int(row.product_no), int(row.unit_seq))


def _join_units(keys: list[UnitKey]) -> str:
    """梱包を画面に出せる形に並べる（``仕上 製造NO 26001 / 梱包連番 1``）。"""
    return ", ".join(
        f"{PROCESS_TYPE_NAMES.get(process, process)} 製造NO {no} / 梱包連番 {seq}"
        for process, no, seq in keys
    )


def _find_child_lots(session: Session, keys: list[LotKey]) -> dict[LotKey, dict]:
    """使う梱包のロットNO・年度・回数を、工程分類＋製造NO から引く。

    在庫の表はロットNO を持たない。一方 ``lot_part_info.part_lot_no`` は
    在庫確定の出庫と React の画面が使うので、ここで引いて書いておく。
    荒茶原料（01）は 製造NO＝原料NO＝ロットNO。
    """
    found: dict[LotKey, dict] = {}
    lots = [k for k in keys if k[0] != MATERIAL_PROCESS_TYPE]
    if lots:
        rows = session.execute(
            select(
                TeLotBaseNew.process_type,
                TeLotBaseNew.product_no,
                TeLotBaseNew.lot_no,
                TeLotUseItem.make_year,
                TeLotUseItem.count,
            )
            .outerjoin(TeLotUseItem, TeLotUseItem.lot_no == TeLotBaseNew.lot_no)
            .where(tuple_(TeLotBaseNew.process_type, TeLotBaseNew.product_no).in_(lots))
        )
        for process, no, lot_no, make_year, count in rows:
            found[(process.strip(), int(no))] = {
                "lot_no": int(lot_no),
                "make_year": (make_year or "").strip(),
                "count": (count or "").strip(),
            }
    materials = [no for process, no in keys if process == MATERIAL_PROCESS_TYPE]
    if materials:
        rows = session.execute(
            select(TeMaterial.material_no, TeMaterial.year).where(
                TeMaterial.material_no.in_(materials)
            )
        )
        for no, year in rows:
            found[(MATERIAL_PROCESS_TYPE, int(no))] = {
                "lot_no": int(no),
                "make_year": f"{int(year):02d}" if year is not None else "",
                "count": "",
            }

    missing = [k for k in keys if k not in found]
    if missing:
        names = ", ".join(f"{PROCESS_TYPE_NAMES.get(p, p)} 製造NO {no}" for p, no in missing)
        raise HTTPException(status_code=404, detail=f"ロットが見つかりません: {names}")
    return found


def _find_item(session: Session, item_no: int) -> TrItem:
    """通称名（商品）を引く。**画面から名前を送らせないため、ここで引き直す。**"""
    item = session.get(TrItem, item_no)
    if item is None:
        raise HTTPException(status_code=404, detail=f"商品が見つかりません: 商品NO {item_no}")
    return item


def _allocate_product_no(session: Session, process_type: str) -> int:
    """工程別番号表へ INSERT し、DB が採番した製造NO を返す。**commit はしない。**"""
    model_cls = PROCESS_TYPE_PRODUCT_NO_TABLE.get(process_type)
    if model_cls is None:
        raise HTTPException(
            status_code=400,
            detail=f"扱えない工程分類です: {process_type}",
        )
    row = model_cls(create_date=datetime.datetime.now())
    session.add(row)
    session.flush()
    if row.serial_no is None:
        session.refresh(row)
    if row.serial_no is None:
        raise HTTPException(
            status_code=500,
            detail="工程別番号表から製造NO を採番できませんでした",
        )
    return int(row.serial_no)


def _allocate_grade_no(session: Session, lot_no: int) -> int:
    """格付NO を採番する（WPF: ``insert into te_grade (lot_no)``）。"""
    row = session.execute(
        text("insert into te_grade (lot_no) values (:lot_no) returning grade_no"),
        {"lot_no": lot_no},
    ).one()
    grade_no = int(row[0])
    if grade_no <= 0:
        raise HTTPException(
            status_code=500,
            detail="te_grade から格付NO を採番できませんでした",
        )
    return grade_no


def _summarize(
    rows: list[TeLotInventory],
    lots: dict[LotKey, dict],
) -> list[Factory2LotUsedPart]:
    """使う梱包を**子ロットごと**に畳む（仕様 3.(8)①）。

    ``rows`` は工程分類・製造NO・梱包連番の昇順で渡ってくる前提。
    ``dict`` は入れた順を保つので、その順のまま並ぶ。

    畳む鍵に**工程分類も入れている**のは、工程をまたぐと製造NO が
    重複するため。工程 03 の 26001 と工程 05 の 26001 を 1 行にしてはいけない。
    """
    totals: dict[LotKey, dict] = {}
    for row in rows:
        process, no, _ = _unit_key(row)
        entry = totals.setdefault(
            (process, no),
            {"lot_name": row.lot_name or "", "unit_count": 0, "use_quantity": Decimal("0")},
        )
        entry["unit_count"] += 1
        entry["use_quantity"] += Decimal(str(row.unit_weight))
    return [
        Factory2LotUsedPart(
            part_lot_no=lots[key]["lot_no"],
            product_no=key[1],
            process_type=key[0],
            lot_name=v["lot_name"],
            unit_count=v["unit_count"],
            use_quantity=float(v["use_quantity"]),
        )
        for key, v in totals.items()
    ]


def _lot_part_info(
    parts: list[Factory2LotUsedPart],
    rows: list[TeLotInventory],
    lots: dict[LotKey, dict],
) -> list[dict]:
    """``te_lot_base_new.lot_part_info`` に書く JSON を組み立てる。

    形は月次生産計画（``te_monthly_plan.lot_part_info``）に合わせてある。
    ``units`` はこの画面のための追加で、**どの梱包を予約したか**はここにしか残らない。
    在庫確定・削除は 工程分類・製造NO・梱包連番 で在庫を探し直す。

    値が空のキーは入れない（React の ``partItemToApiRecord`` と同じ扱い）。
    """
    units_by_lot: dict[LotKey, list[dict]] = {}
    for row in rows:
        process, no, seq = _unit_key(row)
        units_by_lot.setdefault((process, no), []).append(
            {"unit_seq": seq, "unit_weight": float(row.unit_weight)}
        )

    info: list[dict] = []
    for part in parts:
        key = (part.process_type, part.product_no)
        entry: dict = {
            "part_lot_no": part.part_lot_no,
            "process_type": part.process_type,
            "product_no": part.product_no,
            "lot_name": part.lot_name,
            "use_quantity": part.use_quantity,
            "units": units_by_lot[key],
        }
        for name in ("make_year", "count"):
            if lots[key][name]:
                entry[name] = lots[key][name]
        info.append(entry)
    return info


def register_factory2_lot_product(
    session: Session,
    payload: Factory2LotProductRequest,
) -> Factory2LotProductResponse:
    """第2工場ロット製造指示を登録する。

    Raises:
        HTTPException:
            * 400 … 工程分類・茶区分がおかしい
            * 404 … 商品が無い／選んだ梱包が無い
            * 409 … 選んだ梱包が在庫ありでない（別の指示が先に予約した）
    """
    process_type = normalize_process_type(payload.process_type)
    if process_type not in PROCESS_TYPE_PRODUCT_NO_TABLE:
        raise HTTPException(
            status_code=400,
            detail=f"扱えない工程分類です: {payload.process_type}",
        )

    organic = (payload.organic_class or "C").strip().upper()[:1] or "C"
    if organic not in ORGANIC_CLASSES:
        raise HTTPException(
            status_code=400,
            detail=f"扱えない茶区分です: {payload.organic_class}",
        )

    # 通称名は**ここで引き直す**。画面から名前を送らせていない
    item = _find_item(session, payload.item_no)
    item_name = item.item_name or ""
    lot_name = (payload.lot_name or "").strip() or item_name

    # 同じ梱包が重なっていても 1 本として扱う。並びは (工程分類, 製造NO, 梱包連番) の昇順
    wanted = sorted(
        {(normalize_process_type(u.process_type), u.product_no, u.unit_seq) for u in payload.units}
    )
    lot_keys = sorted({(process, no) for process, no, _ in wanted})

    day = payload.work_date or datetime.date.today()
    now = datetime.datetime.now()
    grade_no: int | None = None

    try:
        # ★ 取り出すときに行を押さえる（SELECT ... FOR UPDATE）。
        #    2 台の端末が同じ梱包を同時に選んでも、後から来たほうは
        #    前の commit を待ってから読み直す。
        #    SQLite には FOR UPDATE が無いが SQLAlchemy が黙って省くので、
        #    手元の検証（メモリDB）でもそのまま動く。
        rows = list(
            session.scalars(
                select(TeLotInventory)
                .where(
                    tuple_(
                        TeLotInventory.process_type,
                        TeLotInventory.product_no,
                        TeLotInventory.unit_seq,
                    ).in_(wanted)
                )
                .order_by(
                    TeLotInventory.process_type,
                    TeLotInventory.product_no,
                    TeLotInventory.unit_seq,
                )
                .with_for_update()
            ).all()
        )
        by_key = {_unit_key(r): r for r in rows}

        missing = [key for key in wanted if key not in by_key]
        if missing:
            raise HTTPException(
                status_code=404,
                detail=f"ロット在庫が見つかりません: {_join_units(missing)}",
            )

        used = [by_key[key] for key in wanted]

        # 状態を**ここで**確かめる。画面でも在庫ありだけを出しているが、
        # 一覧を出してからボタンを押すまでに他の端末が予約しているかもしれない
        not_free = [
            _unit_key(r)
            for r in used
            if (r.status or "").strip() != LOT_INVENTORY_STATUS_FREE
        ]
        if not_free:
            raise HTTPException(
                status_code=409,
                detail=(
                    "ほかの端末が先に使いました。『表示』を押し直してください: "
                    f"{_join_units(not_free)}"
                ),
            )

        lots = _find_child_lots(session, lot_keys)
        parts = _summarize(used, lots)

        # ① 製造NO を採番する
        product_no = _allocate_product_no(session, process_type)

        # ② ロット基本情報を足す。製造数は 0 なので状態は 1（仕掛）
        base = TeLotBaseNew(
            process_type=process_type,
            product_no=product_no,
            lot_status=LOT_STATUS_ACTIVE,
            lot_name=lot_name,
            work_date=day,
            organic_class=organic,
            unit_weight=Decimal("0"),
            unit_number=0,
            fraction_weight=Decimal("0"),
            fraction_number=0,
            remarks=payload.remarks,
            update_time=now,
            lot_part_info=_lot_part_info(parts, used, lots),
        )
        session.add(base)
        session.flush()
        if base.lot_no is None:
            session.refresh(base)
        if base.lot_no is None:
            raise HTTPException(
                status_code=500,
                detail="te_lot_base_new からロットNO を採番できませんでした",
            )
        lot_no = int(base.lot_no)

        # ③ 仕上げ茶ロット対象表に親ロット 1 行。子ロットぶんは作らない
        session.add(
            TeLotUseItem(
                lot_no=lot_no,
                use_no=payload.item_no,
                use_name=item_name or None,
                make_year=(payload.make_year or "").strip() or None,
                count=(payload.count or "").strip() or None,
            )
        )

        # ④ 共通情報に 1 行。指示の時点では温度も時刻も分からないので null のまま
        session.add(TeLotCategorysCommon(lot_no=lot_no, update_time=now))

        # ⑤ 使った梱包を予約する。**在庫は減らさず、状態を変える**
        for row in used:
            row.status = LOT_INVENTORY_STATUS_RESERVED

        # ⑥ 有機茶（A）かつ工程 02/05 のときだけ格付NO を採番
        if process_type in GRADE_PROCESS_TYPES and organic == "A":
            grade_no = _allocate_grade_no(session, lot_no)

        session.commit()
    except HTTPException:
        session.rollback()
        raise
    except Exception as exc:  # noqa: BLE001 - 想定外は 500 にまとめて返す
        session.rollback()
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return Factory2LotProductResponse(
        lot_no=lot_no,
        product_no=product_no,
        grade_no=grade_no,
        process_type=process_type,
        item_no=payload.item_no,
        item_name=item_name,
        lot_name=lot_name,
        organic_class=organic,
        lot_status=LOT_STATUS_ACTIVE,
        work_date=day,
        unit_count=len(used),
        total_weight=float(sum(Decimal(str(r.unit_weight)) for r in used)),
        parts=parts,
    )

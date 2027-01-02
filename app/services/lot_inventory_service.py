"""ロット在庫一覧（第2工場ロット製造指示）の検索。

対象は ``te_lot_inventory``。状態が 0（在庫あり）のものだけを返す。

### 絞り込みは 3 つ、どれも任意
| 条件 | 当たる列 | 当て方 |
| --- | --- | --- |
| ``process_type`` | ``process_type`` | 完全一致（01/02/03/04/05） |
| ``product_no`` | ``product_no`` | 完全一致 |
| ``lot_name`` | ``lot_name`` | 部分一致（大文字小文字を無視） |

3 つとも空なら在庫あり全件になる。件数が多くなるので ``limit`` で切る。

### 状態 0 だけを返す理由
2（使用予約）は別の指示が先取りしたもの、1（使用済）は投入先が確定したもの。
どちらも選ばせてはいけない。
**この絞り込みはサーバーが固定する**（画面から変えられない）。
画面の作りを間違えても、予約済みの梱包が選べてしまうことはない。

### 有機区分は在庫の表に無い
ロット側から補う。02〜05 は ``te_lot_base_new``、
01（荒茶原料）は ``te_material``（製造NO＝原料NO）。
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import Select, and_, func, select
from sqlalchemy.orm import Session

from app.entities.te_lot_base_new.model import TeLotBaseNew
from app.entities.te_lot_inventory.model import (
    LOT_INVENTORY_STATUS_FREE,
    TeLotInventory,
)
from app.entities.te_material.model import TeMaterial
from app.schemas.lot_inventory import LotInventoryResponse, LotInventoryRow

#: 画面が何も指定しなかったときの件数上限。
DEFAULT_LIMIT = 2000

#: 画面から指定できる件数上限の上限。
MAX_LIMIT = 5000


def _to_float(value: Decimal | float | None) -> float:
    """``Decimal`` を JSON に出せる ``float`` にする。

    Pydantic v2 は ``Decimal`` を**文字列**で出すので、ここで直しておく。
    重量は NOT NULL なので ``None`` は来ないが、来ても 0 にはしない
    （0 と「分からない」を混ぜない）。
    """
    if value is None:
        return 0.0
    return float(value)


def _clean(value: str | None) -> str | None:
    """``character(1)`` などの空白埋めを落とす。空になったら ``None``。"""
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _apply_filters(
    stmt: Select,
    *,
    process_type: str | None,
    product_no: int | None,
    lot_name: str | None,
) -> Select:
    """絞り込みを足す。渡されなかったものは足さない。"""
    stmt = stmt.where(TeLotInventory.status == LOT_INVENTORY_STATUS_FREE)
    if process_type:
        stmt = stmt.where(TeLotInventory.process_type == process_type)
    if product_no is not None:
        stmt = stmt.where(TeLotInventory.product_no == product_no)
    if lot_name:
        # ilike は PostgreSQL の大文字小文字を無視する部分一致。
        # 入力に % や _ が混ざっても困らないよう、エスケープしてから挟む。
        escaped = lot_name.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(TeLotInventory.lot_name.ilike(f"%{escaped}%", escape="\\"))
    return stmt


def search_lot_inventory(
    session: Session,
    *,
    process_type: str | None = None,
    product_no: int | None = None,
    lot_name: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> LotInventoryResponse:
    """ロット在庫（梱包 1 本＝1 行）を取り出す。

    並びは 製造日 → 製造NO → 梱包連番 → 工程分類 の昇順。
    4 番目に工程分類を入れているのは、工程の絞り込みが任意なので
    製造日・製造NO・梱包連番 の 3 つでは一意に決まらないため
    （工程が違えば製造NO は重複する）。
    """
    total = session.scalar(
        _apply_filters(
            select(func.count()).select_from(TeLotInventory),
            process_type=process_type,
            product_no=product_no,
            lot_name=lot_name,
        )
    )
    total_count = int(total or 0)

    stmt = _apply_filters(
        select(
            TeLotInventory,
            func.coalesce(TeLotBaseNew.organic_class, TeMaterial.organic_class),
        )
        .outerjoin(
            TeLotBaseNew,
            and_(
                TeLotBaseNew.process_type == TeLotInventory.process_type,
                TeLotBaseNew.product_no == TeLotInventory.product_no,
            ),
        )
        .outerjoin(
            TeMaterial,
            and_(
                TeLotInventory.process_type == "01",
                TeMaterial.material_no == TeLotInventory.product_no,
            ),
        ),
        process_type=process_type,
        product_no=product_no,
        lot_name=lot_name,
    )
    stmt = stmt.order_by(
        TeLotInventory.work_date,
        TeLotInventory.product_no,
        TeLotInventory.unit_seq,
        TeLotInventory.process_type,
    ).limit(limit)

    rows = [
        LotInventoryRow(
            unit_seq=int(r.unit_seq),
            product_no=int(r.product_no),
            process_type=(r.process_type or "").strip(),
            unit_weight=_to_float(r.unit_weight),
            work_date=r.work_date,
            lot_name=r.lot_name or "",
            organic_class=(organic_class or "").strip(),
            use_no=int(r.use_no),
            use_name=_clean(r.use_name),
            remarks=_clean(r.remarks),
        )
        for r, organic_class in session.execute(stmt).all()
    ]

    return LotInventoryResponse(
        total=total_count,
        limit=limit,
        truncated=total_count > len(rows),
        rows=rows,
    )

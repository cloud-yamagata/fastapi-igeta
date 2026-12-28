"""第２工場製造実績の検索。

元になった SQL は ``D:\\kotlin\\第2工場製造実績.txt``。
そのままでは通らない箇所が 2 つあったので、ここで直してある。

1. ``a.use_no as`` ``a.use_name as`` … ``as`` の後ろが空で構文エラー。別名を外した。
2. 製造重量 ``b.unit_weight * b.unit_number + b.fraction_weight * b.fraction_number``
   … ``fraction_weight`` / ``fraction_number`` は **NULL 可**。端数のないロットでは
   式全体が NULL になってしまうので ``coalesce`` で 0 を補っている。
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.entities.te_lot_base.model import TeLotBase
from app.entities.te_lot_use_item.model import TeLotUseItem
from app.schemas.factory2_product_result import (
    Factory2ProductResultResponse,
    Factory2ProductResultRow,
)

# 上限を指定しなかったときに使う件数。
# 年度だけで引くと 1 年あたり約 1000 件（2026-12-27 利用者確認）。
# 通常の 1 年分が入りきる値にしてあるので、ここで切られるのは
# 「年度を跨いで溜まっている」「条件の指定を間違えた」といった異常なときだけ。
DEFAULT_LIMIT = 2000

# 指定できる上限の最大。これ以上は受け付けない（422）。
# 携帯端末が一度に受け取って表示できる現実的な上限として置いている。
MAX_LIMIT = 5000

# 製造重量の式。端数が NULL のロットでも 0 として足す。
_PRODUCT_WEIGHT = (
    TeLotBase.unit_weight * TeLotBase.unit_number
    + func.coalesce(TeLotBase.fraction_weight, 0) * func.coalesce(TeLotBase.fraction_number, 0)
)


def _base_query() -> Select:
    """2 つのテーブルを結合しただけの土台。

    ``te_lot_use_item`` の主キーは ``lot_no`` だけなので、この結合は 1 対 1。
    ロットが二重に出ることはない。
    """
    return select(TeLotUseItem, TeLotBase).join(
        TeLotBase, TeLotUseItem.lot_no == TeLotBase.lot_no
    )


def _apply_filters(
    stmt: Select,
    *,
    make_year: str,
    process_type: str | None,
    organic_class: str | None,
    work_date: datetime.date | None,
) -> Select:
    """検索条件を足す。

    **年度は必須。** ``make_year`` が NULL のロットは一生出てこないが、
    それでよいと確認済み（2026-12-27）。
    """
    stmt = stmt.where(TeLotUseItem.make_year == make_year)
    if process_type is not None:
        stmt = stmt.where(TeLotBase.process_type == process_type)
    if organic_class is not None:
        stmt = stmt.where(TeLotBase.organic_class == organic_class)
    if work_date is not None:
        stmt = stmt.where(TeLotBase.work_date == work_date)
    return stmt


def _to_row(use_item: TeLotUseItem, lot_base: TeLotBase, weight: Decimal | None) -> Factory2ProductResultRow:
    return Factory2ProductResultRow(
        lot_no=use_item.lot_no,
        work_date=lot_base.work_date,
        product_no=lot_base.product_no,
        use_no=use_item.use_no,
        use_name=use_item.use_name,
        lot_name=lot_base.lot_name,
        organic_class=lot_base.organic_class,
        process_type=lot_base.process_type,
        make_year=use_item.make_year,
        count=use_item.count,
        # Pydantic v2 は Decimal を JSON で文字列にする。
        # 呼び元が数値として扱えるよう float に落とす（te_store_inventory と同じ作法）
        product_weight=None if weight is None else float(weight),
    )


def search_factory2_product_result(
    session: Session,
    *,
    make_year: str,
    process_type: str | None = None,
    organic_class: str | None = None,
    work_date: datetime.date | None = None,
    limit: int = DEFAULT_LIMIT,
) -> Factory2ProductResultResponse:
    """製造実績を検索する。

    並びは **製造NO の昇順**。製造NO が同じ行が複数あり得るので、
    ロットNO を第 2 キーに足してある。これが無いと上限で切る位置が
    実行のたびに変わり、同じ条件で引いても違う行が落ちることがある。

    全件数は上限とは別に数える。「ちょうど上限と同じ件数だった」のか
    「上限で切られた」のかを呼び元が区別できるようにするため。
    """
    filters = dict(
        make_year=make_year,
        process_type=process_type,
        organic_class=organic_class,
        work_date=work_date,
    )

    total = session.scalar(
        _apply_filters(
            select(func.count()).select_from(TeLotUseItem).join(
                TeLotBase, TeLotUseItem.lot_no == TeLotBase.lot_no
            ),
            **filters,
        )
    ) or 0

    stmt = (
        _apply_filters(_base_query().add_columns(_PRODUCT_WEIGHT.label("product_weight")), **filters)
        .order_by(TeLotBase.product_no, TeLotUseItem.lot_no)
        .limit(limit)
    )

    rows = [_to_row(use_item, lot_base, weight) for use_item, lot_base, weight in session.execute(stmt)]

    return Factory2ProductResultResponse(
        total=total,
        limit=limit,
        truncated=total > len(rows),
        rows=rows,
    )

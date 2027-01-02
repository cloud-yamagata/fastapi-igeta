"""第２工場製造実績 API。

Android アプリ（TeaBlendMobile）の「第２工場製造実績」画面が使う。
仕様は ``D:\\kotlin\\第2工場製造実績.txt``。

**このファイルはテーブル名ではないので、``scripts/gen_entities_from_tsv.py`` に
上書きされない。** ``te_lot_base_new`` / ``te_lot_use_item`` のルーターと
リポジトリは自動生成されるため、そちらには手を入れていない。
"""
from __future__ import annotations

import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.deps import get_session
from app.schemas.factory2_product_result import Factory2ProductResultResponse
from app.services.factory2_product_result_service import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    search_factory2_product_result,
)

router = APIRouter(tags=["factory2_product_result"])

_PATHS = ("/factory2_product_result", "/factory2_product_result/")


@router.get(_PATHS[0], response_model=Factory2ProductResultResponse)
@router.get(_PATHS[1], response_model=Factory2ProductResultResponse, include_in_schema=False)
def get_factory2_product_result(
    make_year: str = Query(min_length=1, description="年度。**必須**"),
    process_type: str | None = Query(
        default=None,
        description="工程分類（02 荒茶配合 / 03 仕上 / 04 火入 / 05 仕上配合）。未指定なら絞り込まない",
    ),
    organic_class: str | None = Query(
        default=None,
        max_length=1,
        description="有機区分（A 有機茶 / B 無農薬 / C 一般茶）。未指定なら絞り込まない",
    ),
    work_date: datetime.date | None = Query(
        default=None,
        description="製造日（作業日）。``2026-03-31`` の形。未指定なら絞り込まない",
    ),
    limit: int = Query(
        default=DEFAULT_LIMIT,
        ge=1,
        le=MAX_LIMIT,
        description=f"返す件数の上限。既定 {DEFAULT_LIMIT} / 最大 {MAX_LIMIT}",
    ),
    session: Session = Depends(get_session),
) -> Factory2ProductResultResponse:
    """製造実績を検索する。並びは製造NO の昇順。

    | 条件 | HTTP | 本文 |
    | --- | --- | --- |
    | 該当あり | 200 | ``{"total": 964, "limit": 2000, "truncated": false, "rows": [...]}`` |
    | 該当なし | 200 | ``{"total": 0, "limit": 2000, "truncated": false, "rows": []}`` |
    | 年度が無い／上限が範囲外 | 422 | FastAPI 既定のバリデーション形式 |

    **該当 0 件を 404 にしていない。** ``te_store_inventory`` は
    「読み取った製造NO が存在しない」をエラーとして扱うため 404 を返すが、
    こちらは条件を指定して探す画面なので、0 件は異常ではない。

    404 を返さないことで、呼び元は
    「404 ＝ この API がまだ入っていない古いサーバー」と素直に判断できる。
    """
    return search_factory2_product_result(
        session,
        make_year=make_year,
        process_type=process_type,
        organic_class=organic_class,
        work_date=work_date,
        limit=limit,
    )

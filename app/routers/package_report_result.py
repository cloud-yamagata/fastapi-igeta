"""パッケージ製造実績 API。

Android アプリ（TeaBlendMobile）の「パッケージ製造実績」画面が使う。
対象は ``te_package_base_new``（パッケージ基本情報）。

**このファイルはテーブル名ではないので、``scripts/gen_entities_from_tsv.py`` に
上書きされない。** ``te_package_base_new`` のルーターとリポジトリは
自動生成されるため、そちらには手を入れていない。

作りは ``factory2_product_result.py``（第２工場製造実績）に合わせてある。
"""
from __future__ import annotations

import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.deps import get_session
from app.schemas.package_report_result import PackageReportResultResponse
from app.services.package_report_result_service import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    search_package_report_result,
)

router = APIRouter(tags=["package_report_result"])

_PATHS = ("/package_report_result", "/package_report_result/")


@router.get(_PATHS[0], response_model=PackageReportResultResponse)
@router.get(_PATHS[1], response_model=PackageReportResultResponse, include_in_schema=False)
def get_package_report_result(
    make_year: int = Query(
        ge=1900,
        le=2999,
        description="年度（作業日の西暦年）。**必須**。4 桁で指定する",
    ),
    lot_status: str | None = Query(
        default=None,
        max_length=1,
        description="ロット状態（1 仕掛 / 4 測定 / 2 完了 / 3 確定）。未指定なら絞り込まない",
    ),
    organic_class: str | None = Query(
        default=None,
        max_length=1,
        description="有機区分（A 有機 / B 無農薬 / C 一般茶）。未指定なら絞り込まない",
    ),
    work_date: datetime.date | None = Query(
        default=None,
        description="作業日。``2026-03-31`` の形。未指定なら絞り込まない",
    ),
    item_no: int | None = Query(
        default=None,
        description="商品NO。商品マスター検索で選ぶ。未指定なら絞り込まない",
    ),
    limit: int = Query(
        default=DEFAULT_LIMIT,
        ge=1,
        le=MAX_LIMIT,
        description=f"返す件数の上限。既定 {DEFAULT_LIMIT} / 最大 {MAX_LIMIT}",
    ),
    session: Session = Depends(get_session),
) -> PackageReportResultResponse:
    """パッケージ製造実績を検索する。並びは製造NO の昇順。

    | 条件 | HTTP | 本文 |
    | --- | --- | --- |
    | 該当あり | 200 | ``{"total": 312, "limit": 2000, "truncated": false, "rows": [...]}`` |
    | 該当なし | 200 | ``{"total": 0, "limit": 2000, "truncated": false, "rows": []}`` |
    | 年度が無い／範囲外／上限が範囲外 | 422 | FastAPI 既定のバリデーション形式 |

    **該当 0 件を 404 にしていない。** 条件を指定して探す画面なので、
    0 件は異常ではなく結果の 1 つ。404 を返さないことで、呼び元は
    「404 ＝ この API がまだ入っていない古いサーバー」と素直に判断できる。

    **使用部品情報（``lot_part_info``）も一緒に返す。** 呼び元は一覧の行を
    押したときに、サーバーへ問い合わせ直さずそれを出す。
    """
    return search_package_report_result(
        session,
        make_year=make_year,
        lot_status=lot_status,
        organic_class=organic_class,
        work_date=work_date,
        item_no=item_no,
        limit=limit,
    )

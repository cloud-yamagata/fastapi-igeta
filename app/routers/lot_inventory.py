"""ロット在庫一覧 API。

Android アプリ（TeaBlendMobile）の
「製造 ＞ 第2工場ロット製造指示」画面が、使う梱包を選ぶために呼ぶ。
対象は ``te_lot_inventory``（ロット在庫情報）。

**このファイルはテーブル名ではないので、``scripts/gen_entities_from_tsv.py`` に
上書きされない。** ``te_lot_inventory`` のモデルは手書きだが、
将来 DB辞書の TSV に載って生成し直されても、ここは残る。

作りは ``unit_stock_transfer.py``（梱包在庫移動実績）に合わせてある。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.deps import get_session
from app.schemas.lot_inventory import LotInventoryResponse
from app.services.lot_inventory_service import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    search_lot_inventory,
)

router = APIRouter(tags=["lot_inventory"])

_PATHS = ("/lot_inventory", "/lot_inventory/")


@router.get(_PATHS[0], response_model=LotInventoryResponse)
@router.get(_PATHS[1], response_model=LotInventoryResponse, include_in_schema=False)
def get_lot_inventory(
    process_type: str | None = Query(
        default=None,
        description="工程分類 01/02/03/04/05。未指定なら絞り込まない",
    ),
    product_no: int | None = Query(
        default=None,
        description="製造NO。未指定なら絞り込まない",
    ),
    lot_name: str | None = Query(
        default=None,
        description="通称名（ロット名）の一部。部分一致。未指定なら絞り込まない",
    ),
    limit: int = Query(
        default=DEFAULT_LIMIT,
        ge=1,
        le=MAX_LIMIT,
        description=f"返す件数の上限。既定 {DEFAULT_LIMIT} / 最大 {MAX_LIMIT}",
    ),
    session: Session = Depends(get_session),
) -> LotInventoryResponse:
    """第2工場のロット在庫（梱包 1 本＝1 行）を取得する。

    ```
    GET /lot_inventory?process_type=03&product_no=26001&lot_name=金&limit=2000
    ```

    | 条件 | HTTP | 本文 |
    | --- | --- | --- |
    | 該当あり | 200 | ``{"total": 312, "limit": 2000, "truncated": false, "rows": [...]}`` |
    | 該当なし | 200 | ``{"total": 0, "limit": 2000, "truncated": false, "rows": []}`` |
    | 上限が範囲外 | 422 | FastAPI 既定のバリデーション形式 |

    ### 絞り込みは 3 つ、どれも任意
    | 条件 | 当たる列 | 当て方 |
    | --- | --- | --- |
    | ``process_type`` | ``process_type`` | 完全一致 |
    | ``product_no`` | ``product_no`` | 完全一致 |
    | ``lot_name`` | ``lot_name`` | 部分一致（大文字小文字を無視） |

    3 つとも渡さなければ在庫あり全件。件数が多くなるので ``limit`` で切り、
    ``total`` と ``truncated`` で切れたことが分かるようにしてある。

    ### サーバーが固定する条件
    状態が 0（在庫あり）のものだけを返す。
    2（使用予約）と 1（使用済）は画面から見えない。
    **この条件は画面から変えられない。**

    **該当 0 件を 404 にしていない。** 0 件は異常ではなく結果の 1 つ。
    404 を返さないことで、呼び元は「404 ＝ この API がまだ入っていない
    古いサーバー」と素直に判断できる。
    """
    return search_lot_inventory(
        session,
        process_type=process_type.strip() if process_type else None,
        product_no=product_no,
        lot_name=lot_name.strip() if lot_name else None,
        limit=limit,
    )

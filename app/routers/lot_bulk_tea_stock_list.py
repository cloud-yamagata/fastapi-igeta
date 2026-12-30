"""ロット別仕上茶在庫一覧 API。

Android アプリ（TeaBlendMobile）の
「各種レポート ＞ ロット別仕上茶在庫一覧」画面が使う。
対象は ``te_store_inventory``（倉庫在庫情報）。

**このファイルはテーブル名ではないので、``scripts/gen_entities_from_tsv.py`` に
上書きされない。** ``te_store_inventory`` のルーターとリポジトリは
自動生成されるため、そちらには手を入れていない。

作りは ``package_report_result.py``（パッケージ製造実績）に合わせてある。
中身の考え方は ``te_store_inventory.py`` をそのまま広げたもの。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.deps import get_session
from app.schemas.lot_bulk_tea_stock_list import LotBulkTeaStockListResponse
from app.services.lot_bulk_tea_stock_list_service import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    search_lot_bulk_tea_stock_list,
)

router = APIRouter(tags=["lot_bulk_tea_stock_list"])

_PATHS = ("/lot_bulk_tea_stock_list", "/lot_bulk_tea_stock_list/")


@router.get(_PATHS[0], response_model=LotBulkTeaStockListResponse)
@router.get(_PATHS[1], response_model=LotBulkTeaStockListResponse, include_in_schema=False)
def get_lot_bulk_tea_stock_list(
    item_no: int | None = Query(
        default=None,
        description="仕上品NO。仕上茶の商品マスター検索で選ぶ。未指定なら絞り込まない",
    ),
    limit: int = Query(
        default=DEFAULT_LIMIT,
        ge=1,
        le=MAX_LIMIT,
        description=f"返す件数の上限。既定 {DEFAULT_LIMIT} / 最大 {MAX_LIMIT}",
    ),
    session: Session = Depends(get_session),
) -> LotBulkTeaStockListResponse:
    """ロット別仕上茶在庫一覧を取得する。

    ```
    GET /lot_bulk_tea_stock_list?item_no=2402&limit=2000
    ```

    | 条件 | HTTP | 本文 |
    | --- | --- | --- |
    | 該当あり | 200 | ``{"total": 312, "limit": 2000, "truncated": false, "rows": [...]}`` |
    | 該当なし | 200 | ``{"total": 0, "limit": 2000, "truncated": false, "rows": []}`` |
    | 仕上品NO が整数でない／上限が範囲外 | 422 | FastAPI 既定のバリデーション形式 |

    ### 抽出条件と検索条件を分けてある
    | | 誰が決めるか | 変えられるか |
    | --- | --- | --- |
    | ``status='0' and product_type='1'`` | **レポートの仕様** | 画面からは変えられない |
    | ``item_no`` | 画面（任意） | 商品マスター検索で選ぶ |

    前者をサーバーに固定してあるのは、条件を変えると別の帳票に
    なってしまうため（:mod:`app.services.lot_bulk_tea_stock_list_service`）。
    絞り込みを増やすときは、ここに任意の ``Query`` を足すだけで済む。

    **該当 0 件を 404 にしていない。** 0 件は異常ではなく結果の 1 つ。
    404 を返さないことで、呼び元は「404 ＝ この API がまだ入っていない
    古いサーバー」と素直に判断できる。
    """
    return search_lot_bulk_tea_stock_list(session, item_no=item_no, limit=limit)

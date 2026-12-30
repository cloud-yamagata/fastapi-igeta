"""梱包在庫移動実績 API。

Android アプリ（TeaBlendMobile）の
「在庫確認 ＞ 梱包在庫移動実績」画面が使う。
対象は ``te_store_history``（倉庫在庫移動履歴）。

**このファイルはテーブル名ではないので、``scripts/gen_entities_from_tsv.py`` に
上書きされない。** ``te_store_history`` のモデルとリポジトリは手書きだが、
将来 DB辞書の TSV に載って生成し直されても、ここは残る。

作りは ``lot_bulk_tea_stock_list.py``（ロット別仕上茶在庫一覧）に合わせてある。

### ``te_store_transfer`` とは別もの
名前が似ているが ``te_store_transfer`` / ``te_store_transfer_fa2``（倉庫移動）は
**重量で動かす別のテーブル**で、そちらには専用のルーターがある。
こちらが扱うのは**梱包 1 本ずつ**の移動履歴。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.deps import get_session
from app.schemas.unit_stock_transfer import UnitStockTransferResponse
from app.services.unit_stock_transfer_service import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    search_unit_stock_transfer,
)

router = APIRouter(tags=["unit_stock_transfer"])

_PATHS = ("/unit_stock_transfer", "/unit_stock_transfer/")


@router.get(_PATHS[0], response_model=UnitStockTransferResponse)
@router.get(_PATHS[1], response_model=UnitStockTransferResponse, include_in_schema=False)
def get_unit_stock_transfer(
    product_no: int | None = Query(
        default=None,
        description="製造NO。未指定なら絞り込まない",
    ),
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
) -> UnitStockTransferResponse:
    """梱包在庫移動実績を取得する。

    ```
    GET /unit_stock_transfer?product_no=26001&item_no=2402&limit=2000
    ```

    | 条件 | HTTP | 本文 |
    | --- | --- | --- |
    | 該当あり | 200 | ``{"total": 312, "limit": 2000, "truncated": false, "rows": [...]}`` |
    | 該当なし | 200 | ``{"total": 0, "limit": 2000, "truncated": false, "rows": []}`` |
    | 条件が整数でない／上限が範囲外 | 422 | FastAPI 既定のバリデーション形式 |

    ### 検索条件は 2 つ、どちらも任意
    | 条件 | 当たる列 | 画面での入れ方 |
    | --- | --- | --- |
    | ``product_no`` | ``te_store_history.product_no`` | 手入力またはバーコード読取 |
    | ``item_no`` | ``te_store_inventory.item_no`` | 仕上茶の商品マスター検索（ZOOM） |

    2 つとも渡せば **and 条件**になる（その仕上茶の、その製造NO の移動だけ）。
    実際には製造NO が決まれば仕上品NO も決まるので同じ結果になるが、
    画面で条件を消し忘れたときに**空になるほうが気づける**ので、
    片方を無視するようなことはしていない。

    ### 抽出条件は持たない
    ロット別仕上茶在庫一覧と違い、サーバーが固定する条件は無い。
    実績は「起きたこと」の記録なので、黙って絞ると記録として使えなくなる
    （:mod:`app.services.unit_stock_transfer_service`）。

    **該当 0 件を 404 にしていない。** 0 件は異常ではなく結果の 1 つ。
    404 を返さないことで、呼び元は「404 ＝ この API がまだ入っていない
    古いサーバー」と素直に判断できる。
    """
    return search_unit_stock_transfer(
        session,
        product_no=product_no,
        item_no=item_no,
        limit=limit,
    )

"""第2工場ロット製造指示 API。

Android アプリ（TeaBlendMobile）の
「製造 ＞ 第2工場ロット製造指示」画面が使う。

**このファイルはテーブル名ではないので、``scripts/gen_entities_from_tsv.py`` に
上書きされない。**

作りは ``package_lot_product.py``（パッケージロット指示）に合わせてある。
一覧は ``lot_inventory.py``、商品ZOOM は既存の ``tr_item`` を使うので、
ここにあるのは登録だけ。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.deps import get_session
from app.schemas.factory2_lot_product import (
    Factory2LotProductRequest,
    Factory2LotProductResponse,
)
from app.services.factory2_lot_product_service import register_factory2_lot_product

router = APIRouter(prefix="/factory2_lot_product", tags=["factory2_lot_product"])


@router.post("/register", response_model=Factory2LotProductResponse)
def post_factory2_lot_product_register(
    payload: Factory2LotProductRequest,
    session: Session = Depends(get_session),
) -> Factory2LotProductResponse:
    """第2工場ロット製造指示を登録する。

    ```
    POST /factory2_lot_product/register
    {
      "process_type": "05",
      "item_no": 2402,
      "organic_class": "A",
      "make_year": "26",
      "count": "1",
      "units": [ {"process_type": "03", "product_no": 26001, "unit_seq": 1},
                 {"process_type": "03", "product_no": 26001, "unit_seq": 2} ]
    }
    ```

    | 条件 | HTTP | 本文 |
    | --- | --- | --- |
    | 登録できた | 200 | ``{"ok": true, "lot_no": 18090, "product_no": 26050, ...}`` |
    | 工程分類・茶区分がおかしい | 400 | ``{"detail": "..."}`` |
    | 商品／梱包が無い | 404 | ``{"detail": "..."}`` |
    | 梱包が在庫ありでない | 409 | ``{"detail": "ほかの端末が先に使いました。..."}`` |
    | 本文の形が違う | 422 | FastAPI 既定のバリデーション形式 |

    ### 画面から送らないもの
    | | 理由 |
    | --- | --- |
    | 商品名 | ``item_no`` からサーバーが引き直す。選び直しの取りこぼしを無くす |
    | 投入量 | 「選んだ梱包重量の総和」と決まっている。サーバーが在庫から読む |
    | 梱包重量 | 同上 |
    | 生産日 | 省略するとサーバーの今日。端末の時計に左右されない |

    ### 409 を返す場面
    一覧は在庫あり（状態 0）だけを出しているが、一覧を出してから
    登録を押すまでの間に、別の端末が同じ梱包を予約することがある。
    登録の瞬間にもう一度確かめ、1 本でも在庫ありでなければ**何も書かずに**弾く。
    画面は「『表示』を押し直してください」と出して一覧を取り直す。
    """
    return register_factory2_lot_product(session, payload)

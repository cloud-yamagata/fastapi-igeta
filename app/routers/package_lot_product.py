"""パッケージロット指示 API（製造 ＞ パッケージロット指示。Android アプリ）。

仕様は ``D:\\kotlin\\パッケージロット投入指示.txt``。

| 道筋 | 仕様の番号 | 役目 |
| --- | --- | --- |
| ``GET  /package_lot_product/use_tea/{item_no}`` | ②③ | 商品NO から使用茶を決めて返す |
| ``POST /package_lot_product/register``          | ⑦  | 登録・在庫の投入・履歴 |

### 一覧（仕様④）の口はここに無い
「第３工場にある、その使用茶の梱包を並べる」のは、仕上茶集計の画面が使っている
``GET /te_store_inventory/by_item/{item_no}?store_no=3&status=0`` と**同じもの**。
同じ一覧を 2 つの口から取れるようにすると、
片方だけ直したときに画面ごとに見える在庫が変わるため、新しく作っていない。

### ファイル名について
``app/routers/<テーブル名>.py`` は ``scripts/gen_entities_from_tsv.py`` が
自動生成・上書きする。テーブル名ではない名前にしてあるので上書きされない。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.deps import get_session
from app.schemas.package_lot_product import (
    PackageLotProductRequest,
    PackageLotProductResponse,
    UseTeaInfoResponse,
)
from app.services.package_lot_product_service import (
    find_use_tea,
    register_package_lot_product,
)

router = APIRouter(tags=["package_lot_product"])

# 末尾の `/` の有無どちらでも届くようにしておく。
# Android 側の baseUrl の付け方が変わっても 307 を挟まずに済む。
_REGISTER_PATHS = ("/package_lot_product/register", "/package_lot_product/register/")


@router.get(
    "/package_lot_product/use_tea/{item_no}",
    response_model=UseTeaInfoResponse,
)
def get_package_lot_use_tea(
    item_no: int,
    session: Session = Depends(get_session),
) -> UseTeaInfoResponse:
    """②③ 商品NO から使用茶NO（原料茶NO）と使用茶名を返す。

    ``tr_item_bom``（商品原料対照表）は ``parent_item_no`` が主キーなので、
    **1 つの商品につき原料茶は 1 つ**に決まる。

    | 条件 | HTTP | 本文 |
    | --- | --- | --- |
    | 該当あり | 200 | 商品名・有機区分・使用茶NO・使用茶名 |
    | 商品マスタに無い | 404 | ``{"detail": "商品マスタにありません: ..."}`` |
    | 原料対照表に無い | 404 | ``{"detail": "商品原料対照表にありません: ..."}`` |
    | 使用茶が商品マスタに無い | 404 | ``{"detail": "使用茶が商品マスタにありません: ..."}`` |
    | 商品NO が整数でない | 422 | FastAPI 既定のバリデーション形式 |

    商品名と有機区分も返しているのは、登録のときにサーバーが
    ``te_package_base_new`` へ書く値を**押す前に画面でも見せられる**ようにするため。
    画面から送り返させてはいない。
    """
    return find_use_tea(session, item_no)


@router.post(_REGISTER_PATHS[0], response_model=PackageLotProductResponse)
@router.post(_REGISTER_PATHS[1], response_model=PackageLotProductResponse, include_in_schema=False)
def post_package_lot_product_register(
    payload: PackageLotProductRequest,
    session: Session = Depends(get_session),
) -> PackageLotProductResponse:
    """⑦ パッケージロットを登録し、使った仕上茶の梱包を投入済みにする。

    書くもの（**4 つを同じトランザクションで**）:

    | 順 | テーブル | 何をするか |
    | --- | --- | --- |
    | ① | ``package_no``          | 製造NO を採番 |
    | ② | ``te_package_base_new`` | パッケージ基本情報を 1 行 |
    | ③ | ``te_store_inventory``  | 使った梱包の ``status`` → ``1`` |
    | ④ | ``te_store_history``    | 梱包 1 本につき 1 行（``transfer_type='4'`` / 事由「パッケージロット投入」） |

    | 条件 | HTTP | 本文 |
    | --- | --- | --- |
    | 成功 | 200 | 採番された製造NO と内訳 |
    | 製造NO が上限を超えた | 400 | ``{"detail": "使用できる製造NO は 3 件までです: ..."}`` |
    | 商品／原料対照表に無い | 404 | ``{"detail": "..."}`` |
    | 在庫が無い | 404 | ``{"detail": "在庫が見つかりません: ..."}`` |
    | 第３工場に無い／在庫ありでない | 409 | ``{"detail": "..."}`` |
    | 梱包の指定が無い | 422 | FastAPI 既定のバリデーション形式（``min_length=1``） |

    上限（3 件）の値は :data:`app.schemas.package_lot_product.MAX_USE_LOTS` が持つ。

    **1 本でも条件に合わなければ、何も書かずに失敗する。**
    二度押ししたときは 2 回目が 409 になるので、
    画面は「すでに投入済み」として扱える。
    """
    use_tea, product_no, work_date, lots = register_package_lot_product(session, payload)
    return PackageLotProductResponse(
        ok=True,
        product_no=product_no,
        item_no=use_tea.item_no,
        item_name=use_tea.item_name,
        organic_class=use_tea.organic_class,
        lot_status="1",
        work_date=work_date,
        use_tea_no=use_tea.use_tea_no,
        use_tea_name=use_tea.use_tea_name,
        unit_count=sum(lot.unit_count for lot in lots),
        total_weight=round(sum(lot.weight for lot in lots), 2),
        lots=lots,
    )

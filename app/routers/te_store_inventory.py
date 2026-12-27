"""te_store_inventory API（倉庫在庫情報）。

Android アプリ（TeaBlendMobile）が次の 2 通りで引く。

* **製造NO** で引く（第２工場仕上茶ロット確認）… ``/te_store_inventory/{product_no}``
* **仕上品NO** で引く（第２工場仕上茶集計）… ``/te_store_inventory/by_item/{item_no}``

主キーは ``(product_no, unit_seq)`` のため、**どちらも梱包 1 本が 1 行**として返る。
製造NO ごとのまとめ（ロットサイズの集計）は呼び元の画面で行う。
"""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.deps import get_session
from app.entities.te_store_inventory.model import TeStoreInventory
from app.entities.te_store_inventory.repository import TeStoreInventoryRepository

router = APIRouter(tags=["te_store_inventory"])

# 返す列。テーブルには他に remarks があるが、
# 呼び元が使う分だけに絞っている。増やす場合はここに列名を足すだけでよい。
#
# 2026-12-26 追加：第２工場仕上茶ロット確認の画面が次の 3 列を使う。
#   work_date    … 画面には「製造日」として出す
#   product_name … 製造名
#   store_no     … 倉庫NO。画面側で "2"（第２工場）に絞り込む
# 絞り込みを API ではなく画面側でやっているのは、倉庫NO が
# 「その画面の表示条件」であって API の仕様ではないため。
# 第３工場の画面も同じ API のまま条件だけ変えれば済む。
#
# 2026-12-26 追加：第２工場仕上茶集計の画面が status（状態）も使う。
# こちらは件数が多くなりうるため、絞り込みは by_item の**問い合わせ条件**で行う。
# ただし条件の値（"2" / "0"）を決めるのは呼び元の画面で、この API は値を持たない。
#
# 2026-12-27 追加：同じ画面が product_type（製造種別）を一覧の 2 段目に出す。
# コードから名称（1:製造 / 2:仕入 / 3:ブレンド）への読み替えは**呼び元**で行う。
# 区分は今後増える見込みで、サーバーに名称を持たせると
# アプリとサーバーの両方を入れ替えないと増やせなくなるため。
_RESPONSE_KEYS = (
    "product_no",
    "unit_seq",
    "unit_weight",
    "item_no",
    "item_name",
    "work_date",
    "product_name",
    "product_type",
    "store_no",
    "status",
)


def _cell(v: object) -> object:
    """JSON に載せられる形へ直す。

    Pydantic v2 は ``Decimal`` を JSON で **文字列**（``"25.00"``）にする。
    呼び元が数値として扱えるよう ``float`` に変換しておく。
    他のルーター（vi_factory3_stoc 等）と同じ作法。
    """
    if v is None:
        return None
    if hasattr(v, "isoformat"):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    return v


def _to_dict(row: TeStoreInventory) -> dict:
    return {k: _cell(getattr(row, k)) for k in _RESPONSE_KEYS}


@router.get("/te_store_inventory/", response_model=list[dict])
def list_te_store_inventory(session: Session = Depends(get_session)) -> list[dict]:
    """全件を返す。動作確認用。"""
    return [_to_dict(row) for row in TeStoreInventoryRepository.list_all(session)]


# ★ この定義は ``/te_store_inventory/{product_no}`` より**前**に置くこと。
#    パスの段数が違う（by_item/{item_no} は 2 段）ので実際には取り違えないが、
#    先に書いておけば、あとで ``{product_no:path}`` のような定義に変えられても安全。
@router.get("/te_store_inventory/by_item/{item_no}", response_model=list[dict])
def get_te_store_inventory_by_item_no(
    item_no: int,
    store_no: str | None = Query(default=None, max_length=1, description="倉庫NO。未指定なら絞り込まない"),
    status: str | None = Query(default=None, max_length=1, description="状態。未指定なら絞り込まない"),
    session: Session = Depends(get_session),
) -> list[dict]:
    """仕上品NO（商品コード）で検索し、該当する梱包を**すべて**返す。

    並びは ``(製造NO, 梱包連番)`` の昇順。**製造NO ごとのまとめはしない。**
    梱包重量の合計（ロットサイズ）をどう出すかは画面の都合なので、
    呼び元で製造NO ごとに集計する。

    | 条件 | HTTP | 本文 |
    | --- | --- | --- |
    | 該当あり | 200 | 行の配列 |
    | 該当なし | 404 | ``{"detail": "該当する在庫がありません: 仕上品NO 2402 ..."}`` |
    | 仕上品NO が整数でない | 422 | FastAPI 既定のバリデーション形式 |

    ``store_no`` / ``status`` は**呼び元が値を決める**問い合わせ条件。
    第２工場仕上茶集計の画面は ``store_no=2&status=0`` を付けて呼ぶ。
    ここに既定値を持たせていないのは、第３工場など別の画面が
    同じ API を別の条件で使えるようにするため。
    """
    rows = TeStoreInventoryRepository.list_by_item_no(
        session,
        item_no,
        store_no=store_no,
        status=status,
    )
    if not rows:
        condition = f"仕上品NO {item_no}"
        if store_no is not None:
            condition += f" / 倉庫NO {store_no}"
        if status is not None:
            condition += f" / 状態 {status}"
        raise HTTPException(status_code=404, detail=f"該当する在庫がありません: {condition}")
    return [_to_dict(row) for row in rows]


@router.get("/te_store_inventory/{product_no}", response_model=list[dict])
def get_te_store_inventory_by_product_no(
    product_no: int,
    session: Session = Depends(get_session),
) -> list[dict]:
    """製造NO で検索し、該当する梱包を**すべて**返す。

    | 条件 | HTTP | 本文 |
    | --- | --- | --- |
    | 該当あり | 200 | 行の配列（梱包連番の昇順） |
    | 該当なし | 404 | ``{"detail": "未登録の製造NO です: 26001"}`` |
    | 製造NO が整数でない | 422 | FastAPI 既定のバリデーション形式 |

    **該当 0 件を「空の配列 + 200」ではなく 404 にしている。**
    呼び元が「読み取った製造NO が存在しない」ことをエラーとして扱えるようにするため。
    既存ルーターの作法（``HTTPException``）にも揃う。
    """
    rows = TeStoreInventoryRepository.list_by_product_no(session, product_no)
    if not rows:
        raise HTTPException(status_code=404, detail=f"未登録の製造NO です: {product_no}")
    return [_to_dict(row) for row in rows]

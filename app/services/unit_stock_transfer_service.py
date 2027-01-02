"""梱包在庫移動実績の取得。

対象は ``te_store_history``（倉庫在庫移動履歴）。
品物の素性（仕上品NO・仕上品名・製造名・梱包重量）だけを
``te_store_inventory``（倉庫在庫情報）から**外部結合で**補う。

結合の考え方と、なぜ外部結合なのかは
:mod:`app.schemas.unit_stock_transfer` に書いてある。

### 抽出条件を持たない
ロット別仕上茶在庫一覧は ``status='0' and product_type='1'`` を
レポートの仕様としてサーバーに固定していたが、**この画面には無い**。
実績は「起きたこと」の記録なので、絞り込むと記録として使えなくなる。
画面から渡せる 2 つ（製造NO・仕上品NO）だけが条件で、どちらも任意。
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import Select, and_, func, select
from sqlalchemy.orm import Session

from app.entities.te_store_history.model import TeStoreHistory
from app.entities.te_store_inventory.model import TeStoreInventory
from app.schemas.unit_stock_transfer import (
    UnitStockTransferResponse,
    UnitStockTransferRow,
)

# 上限を指定しなかったときに使う件数。
# パッケージ製造実績・ロット別仕上茶在庫一覧と同じ値にしてある。
DEFAULT_LIMIT = 2000

# 指定できる上限の最大。これ以上は受け付けない（422）。
MAX_LIMIT = 5000

#: 倉庫在庫情報を繋ぐ条件。``te_store_inventory`` の主キーがこの 2 列。
#:
#: **1 つの式にまとめてある。** 件数を数えるときと行を取るときで
#: 同じ結合を使うので、片方だけ直して食い違うことが無いようにしている。
_JOIN_ON = and_(
    TeStoreInventory.product_no == TeStoreHistory.product_no,
    TeStoreInventory.unit_seq == TeStoreHistory.unit_seq,
)


def _to_float(value: Any) -> float | None:
    """``Numeric`` を JSON に載せられる数にする。

    Pydantic v2 は ``Decimal`` を JSON で**文字列**（``"25.00"``）にしてしまう。
    呼び元（Android）が数値として扱えるよう ``float`` に直す。

    **``None`` は ``None`` のまま返す。** 外部結合で倉庫在庫情報が
    引けなかったときに 0.0 へ潰すと、「重量 0」と区別がつかなくなる。
    """
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def _apply_filters(
    stmt: Select,
    *,
    product_no: int | None = None,
    item_no: int | None = None,
) -> Select:
    """検索条件を足す。**どちらも任意。**

    | 条件 | 当たる列 | 未指定なら |
    | --- | --- | --- |
    | ``product_no`` | ``te_store_history.product_no`` | 絞り込まない |
    | ``item_no`` | ``te_store_inventory.item_no`` | 絞り込まない |

    ### 仕上品NO は結合先の列
    ``te_store_history`` は仕上品NO を持っていないので、
    結合した ``te_store_inventory`` 側に条件を当てる。
    外部結合なので、倉庫在庫情報が引けない履歴はこの条件で落ちる
    （理由は :mod:`app.schemas.unit_stock_transfer`）。
    """
    if product_no is not None:
        stmt = stmt.where(TeStoreHistory.product_no == product_no)
    if item_no is not None:
        stmt = stmt.where(TeStoreInventory.item_no == item_no)
    return stmt


def search_unit_stock_transfer(
    session: Session,
    *,
    product_no: int | None = None,
    item_no: int | None = None,
    limit: int = DEFAULT_LIMIT,
) -> UnitStockTransferResponse:
    """梱包在庫移動実績を取得する。

    並びは **移動日 → 製造NO → 梱包連番**（すべて昇順）。2026-12-30 の指示による。

    ### 4 番目の鍵に履歴NO を置いている
    指示は 3 つだが、**同じ梱包が同じ日に 2 回動くことがある**
    （受入とロット投入が同じ日、など）。3 つだけでは並びが決まらず、
    問い合わせのたびに順番が入れ替わり得る。
    ``history_no`` は DB が ``serial`` で採番する通し番号なので、
    そこまで同じなら**登録した順**になる。

    ### 上限で切られると古いほうが残る
    昇順なので、件数が上限（[DEFAULT_LIMIT]）を超えたときに
    消えるのは**新しいほう**。切られたことは ``truncated`` で呼び元に伝わるので、
    その場合は製造NO などで絞ってもらう。

    ### 件数は上限とは別に数える
    「ちょうど上限と同じ件数だった」のか「上限で切られた」のかを
    呼び元が区別できるようにするため。
    数えるのは**履歴の行数**で、一覧の行数と同じ意味になる。
    """
    total = session.scalar(
        _apply_filters(
            select(func.count())
            .select_from(TeStoreHistory)
            .outerjoin(TeStoreInventory, _JOIN_ON),
            product_no=product_no,
            item_no=item_no,
        )
    ) or 0

    stmt = (
        _apply_filters(
            select(
                TeStoreHistory.history_no,
                TeStoreHistory.transfer_date,
                TeStoreHistory.product_no,
                TeStoreHistory.unit_seq,
                TeStoreHistory.store_no,
                TeStoreHistory.transfer_type,
                TeStoreHistory.reason,
                TeStoreHistory.remarks,
                TeStoreInventory.unit_weight,
                TeStoreInventory.item_no,
                TeStoreInventory.item_name,
                TeStoreInventory.product_name,
            ).outerjoin(TeStoreInventory, _JOIN_ON),
            product_no=product_no,
            item_no=item_no,
        )
        .order_by(
            TeStoreHistory.transfer_date,
            TeStoreHistory.product_no,
            TeStoreHistory.unit_seq,
            # 4 番目の鍵。指定は 3 つまでだが、同じ梱包が同じ日に 2 回動くことがある
            # （受入とロット投入が同日など）。そこまで同じなら登録した順にする
            TeStoreHistory.history_no,
        )
        .limit(limit)
    )

    rows = [
        UnitStockTransferRow(
            history_no=row.history_no,
            transfer_date=row.transfer_date,
            product_no=row.product_no,
            unit_seq=row.unit_seq,
            # character(1) は PostgreSQL が空白で埋めて返すことがある
            store_no=(row.store_no or "").strip(),
            transfer_type=(row.transfer_type or "").strip(),
            reason=row.reason,
            remarks=row.remarks,
            unit_weight=_to_float(row.unit_weight),
            item_no=row.item_no,
            item_name=row.item_name,
            product_name=row.product_name,
        )
        for row in session.execute(stmt)
    ]

    return UnitStockTransferResponse(
        total=total,
        limit=limit,
        truncated=total > len(rows),
        rows=rows,
    )

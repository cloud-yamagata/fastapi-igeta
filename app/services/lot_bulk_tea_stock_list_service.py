"""ロット別仕上茶在庫一覧の取得。

対象は ``te_store_inventory``（倉庫在庫情報）**1 テーブルだけ**。
梱包 1 本が 1 行なので、**製造NO でまとめて**から 1 行にする。

絞り込みの規則と、React 版との違いは
:mod:`app.schemas.lot_bulk_tea_stock_list` に書いてある。
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import Select, case, distinct, func, select
from sqlalchemy.orm import Session

from app.entities.te_store_inventory.model import TeStoreInventory
from app.schemas.lot_bulk_tea_stock_list import (
    LotBulkTeaStockListResponse,
    LotBulkTeaStockRow,
)

# 上限を指定しなかったときに使う件数。
# パッケージ製造実績・第２工場製造実績と同じ値にしてある。
DEFAULT_LIMIT = 2000

# 指定できる上限の最大。これ以上は受け付けない（422）。
MAX_LIMIT = 5000

# ----- 抽出条件。**値をここに閉じ込めている** -----
#
# te_store_inventory.py（第２工場仕上茶ロット確認／集計）は、倉庫NO や状態を
# 「呼び元の画面が決める問い合わせ条件」として外から受け取っていた。
# こちらは逆に、**レポートの仕様として固定**している。
# ロット別仕上茶在庫一覧は「在庫として生きている自社製造品」を数える帳票で、
# 条件を変えると別の帳票になってしまうため、画面から変えられないほうがよい。

#: 状態。``0`` ＝在庫として生きている梱包。
STATUS_IN_STOCK = "0"

#: 製造種別。``1`` ＝製造（自社で作ったもの）。名称は ``data/ProductTypes.kt`` にある。
PRODUCT_TYPE_MANUFACTURE = "1"

#: 倉庫NO。第3工場。
STORE_NO_FACTORY3 = "3"

#: 倉庫NO。第2工場。
STORE_NO_FACTORY2 = "2"


def _to_float(value: Any) -> float:
    """``Numeric`` の合計を JSON に載せられる数にする。

    Pydantic v2 は ``Decimal`` を JSON で**文字列**（``"25.00"``）にしてしまう。
    呼び元（Android）が数値として扱えるよう ``float`` に直す。
    ``te_store_inventory.py`` の ``_cell()`` と同じ作法。

    合計が NULL になることは無い（下の [_store_weight] が該当なしを 0 にしている）が、
    万一 NULL が来ても 0.0 として扱い、画面が落ちないようにしている。
    """
    if value is None:
        return 0.0
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def _store_weight(store_no: str):
    """ある倉庫にある梱包重量の合計を表す式。

    ``sum(case when store_no = '3' then unit_weight else 0 end)``

    **``where`` で倉庫を絞らずに ``case`` で足し分けている。** こうすると
    1 回の問い合わせで第3工場と第2工場の両方が出るうえ、
    片方の工場にしか無いロットも 1 行として残る。
    倉庫ごとに 2 回引いて突き合わせるより、ずれようがない。

    ``else 0`` を置いてあるので、該当する梱包が 1 本も無くても
    合計は NULL ではなく 0 になる。
    """
    return func.sum(
        case(
            (TeStoreInventory.store_no == store_no, TeStoreInventory.unit_weight),
            else_=0,
        )
    )


def _apply_filters(stmt: Select, *, item_no: int | None = None) -> Select:
    """抽出条件と検索条件を足す。

    ### 抽出条件（レポートの仕様。画面から変えられない）
    ``status = '0' and product_type = '1'``。
    値の意味は [STATUS_IN_STOCK] / [PRODUCT_TYPE_MANUFACTURE] に書いてある。
    どちらも ``not null`` の列なので、条件から漏れる行は無い。

    ### 検索条件（画面が決める。任意）
    ``item_no``（仕上品NO）。未指定なら絞り込まない。

    **梱包の行に対して絞っている（まとめる前）。** ``item_no`` は
    同じ製造NO の中では同じ値なので、先に絞っても後で絞っても結果は同じ。
    先に絞るほうが、まとめる対象が減るぶん速いうえ索引も効く。
    """
    stmt = stmt.where(
        TeStoreInventory.status == STATUS_IN_STOCK,
        TeStoreInventory.product_type == PRODUCT_TYPE_MANUFACTURE,
    )
    if item_no is not None:
        stmt = stmt.where(TeStoreInventory.item_no == item_no)
    return stmt


def search_lot_bulk_tea_stock_list(
    session: Session,
    *,
    item_no: int | None = None,
    limit: int = DEFAULT_LIMIT,
) -> LotBulkTeaStockListResponse:
    """ロット別仕上茶在庫一覧を取得する。

    並びは **仕上品NO → 製造NO の昇順**。同じ仕上品のロットが隣り合うので、
    「この商品の在庫はどのロットにどれだけあるか」を上から順に読める
    （``各種レポートSQL/ロット別仕上茶在庫一覧.sql`` の並びと同じ考え方）。

    ### 製造NO だけでまとめている
    ``group by product_no`` のみ。仕上品NO・仕上品名・製造日・製造名も
    まとめの対象だが、**同じ製造NO の中では同じ値**（1 本のロットを
    梱包に分けただけ）なので、``min()`` はその値をそのまま拾う。

    仕上品NO などを ``group by`` に並べていないのは、万一データが
    ばらついていたときに**同じ製造NO が 2 行に割れる**のを避けるため。
    一覧の 1 行＝製造NO 1 本であることは、どんなデータでも崩れない。

    全件数は上限とは別に数える。「ちょうど上限と同じ件数だった」のか
    「上限で切られた」のかを呼び元が区別できるようにするため。
    数えるのは**製造NO の数**（``count(distinct product_no)``）で、
    まとめた後の行数と同じ意味になる。
    """
    total = session.scalar(
        _apply_filters(
            select(func.count(distinct(TeStoreInventory.product_no)))
            .select_from(TeStoreInventory),
            item_no=item_no,
        )
    ) or 0

    stmt = (
        _apply_filters(
            select(
                TeStoreInventory.product_no,
                func.min(TeStoreInventory.work_date).label("work_date"),
                func.min(TeStoreInventory.item_no).label("item_no"),
                func.min(TeStoreInventory.item_name).label("item_name"),
                func.min(TeStoreInventory.product_name).label("product_name"),
                _store_weight(STORE_NO_FACTORY3).label("factory3_weight"),
                _store_weight(STORE_NO_FACTORY2).label("factory2_weight"),
            ),
            item_no=item_no,
        )
        .group_by(TeStoreInventory.product_no)
        .order_by(func.min(TeStoreInventory.item_no), TeStoreInventory.product_no)
        .limit(limit)
    )

    rows = [
        LotBulkTeaStockRow(
            product_no=row.product_no,
            work_date=row.work_date,
            item_no=row.item_no,
            item_name=row.item_name,
            product_name=row.product_name,
            factory3_weight=_to_float(row.factory3_weight),
            factory2_weight=_to_float(row.factory2_weight),
        )
        for row in session.execute(stmt)
    ]

    return LotBulkTeaStockListResponse(
        total=total,
        limit=limit,
        truncated=total > len(rows),
        rows=rows,
    )

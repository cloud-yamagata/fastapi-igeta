"""第２工場製造実績の応答スキーマ。

元の仕様は ``D:\\kotlin\\第2工場製造実績.txt``。
``te_lot_use_item``（仕上げ茶ロット対象表）と ``te_lot_base_new``（ロット基本情報）を
ロットNO で内部結合した 1 行が 1 件。
"""
from __future__ import annotations

import datetime

from pydantic import BaseModel, Field


class Factory2ProductResultRow(BaseModel):
    """製造実績 1 件。

    | 画面項目 | ここでの名前 | 元の列 |
    | --- | --- | --- |
    | ロットNo | ``lot_no`` | ``a.lot_no`` |
    | 製造日 | ``work_date`` | ``b.work_date`` |
    | 製造No | ``product_no`` | ``b.product_no`` |
    | 仕上茶No | ``use_no`` | ``a.use_no`` |
    | 仕上茶名 | ``use_name`` | ``a.use_name`` |
    | 製造名 | ``lot_name`` | ``b.lot_name`` |
    | 有機区分 | ``organic_class`` | ``b.organic_class`` |
    | 工程分類 | ``process_type`` | ``b.process_type`` |
    | 年度 | ``make_year`` | ``a.make_year`` |
    | 回数 | ``count`` | ``a.count`` |
    | 製造重量 | ``product_weight`` | 計算（下記） |

    ``lot_name`` は DB辞書の論理名では「ロット名」だが、
    **画面では「製造名」として出す**（2026-12-27 利用者確認済み）。

    区分（工程分類・有機区分）は**コードのまま返す**。名称への読み替えは
    呼び元（Android アプリ）で行う。区分は今後増える見込みで、
    サーバーに名称を持たせると両方を入れ替えないと増やせなくなるため。
    """

    lot_no: int = Field(description="ロットNO")
    work_date: datetime.date | None = Field(default=None, description="作業日。画面では「製造日」")
    product_no: int = Field(description="製造NO")
    use_no: int = Field(description="仕上茶NO")
    use_name: str | None = Field(default=None, description="仕上茶名。DB で NULL 可")
    lot_name: str | None = Field(default=None, description="製造名（DB辞書の論理名は「ロット名」）")
    organic_class: str | None = Field(default=None, description="有機区分（A 有機茶 / B 無農薬 / C 一般茶）")
    process_type: str | None = Field(default=None, description="工程分類（02 荒茶配合 / 03 仕上 / 04 火入 / 05 仕上配合）")
    make_year: str | None = Field(default=None, description="年度。DB は文字列型")
    count: str | None = Field(default=None, description="回数。DB は文字列型")
    product_weight: float | None = Field(
        default=None,
        description="製造重量 = 梱包重量 × 梱包数 + 端数重量 × 端数本数",
    )


class Factory2ProductResultResponse(BaseModel):
    """製造実績の検索結果。

    **件数が多いので上限を設けている。** 上限で切られたかどうかを
    呼び元が判断できるよう、全件数（[total]）も一緒に返す。
    行の配列だけを返すと「ちょうど上限と同じ件数」と「切られた」の区別が付かない。
    """

    total: int = Field(description="条件に合う全件数。上限で切る前の数")
    limit: int = Field(description="このとき使った上限")
    truncated: bool = Field(description="上限で切られたか。true なら条件を絞る必要がある")
    rows: list[Factory2ProductResultRow] = Field(description="製造NO の昇順。最大 limit 件")

"""ロット在庫一覧 API スキーマ（第2工場ロット製造指示。Android アプリ）。

仕様は ``D:\\kotlin\\第2工場ロット製造指示.txt`` の 9. を参照。
対象は ``te_lot_inventory``（ロット在庫情報）。

### ``vi_factory2_stock`` を使っていない理由
React 版の第2工場ロット製造登録は、在庫をビュー ``vi_factory2_stock``
（ロット単位の残量）から出している。
この画面は**梱包 1 本ずつ**選ぶので、残量だけでは足りない。
ビューは使わない、という前提をいただいている。

### ファイル名について
``app/schemas/<テーブル名>.py`` ではないので、
``scripts/gen_entities_from_tsv.py`` に上書きされない。
"""
from __future__ import annotations

import datetime

from pydantic import BaseModel, Field


class LotInventoryRow(BaseModel):
    """ロット在庫 1 行＝梱包 1 本。

    画面のチェックは主キーの **工程分類＋製造NO＋梱包連番** で管理する。
    製造NO は工程ごとに採番するので、工程をまたぐと重複する。
    """

    unit_seq: int = Field(..., description="梱包連番")
    product_no: int = Field(..., description="製造NO。工程が違えば重複する")
    process_type: str = Field(..., description="工程分類 01/02/03/04/05")
    unit_weight: float = Field(..., description="梱包重量(Kg)")
    work_date: datetime.date = Field(..., description="製造日")
    lot_name: str = Field(..., description="ロット名")
    organic_class: str = Field(..., description="有機区分 A/B/C")
    use_no: int = Field(..., description="仕上茶NO")
    use_name: str | None = Field(default=None, description="仕上茶名")
    remarks: str | None = Field(default=None, description="摘要")


class LotInventoryResponse(BaseModel):
    """ロット在庫一覧の応答。

    ``total`` は上限で切る**前**の件数。
    画面は「全 ``total`` 件中 ``len(rows)`` 件」と出せる。
    """

    total: int = Field(..., description="条件に合う件数（上限で切る前）")
    limit: int = Field(..., description="使われた上限")
    truncated: bool = Field(..., description="上限で切られたか")
    rows: list[LotInventoryRow] = Field(
        ...,
        description="製造日 → 製造NO → 梱包連番 → 工程分類 の昇順。最大 limit 件",
    )

"""ロット別仕上茶在庫一覧の応答スキーマ。

Android アプリ（TeaBlendMobile）の「各種レポート ＞ ロット別仕上茶在庫一覧」が使う。

### 元は ``te_store_inventory``（倉庫在庫情報）1 テーブル
同じ名前のレポートが React 版にもあるが（``react_src/src/reports/defs/
LotBulkTeaStockList.yaml``）、あちらは ``te_store_transfer``（倉庫移動）の
入出庫を足し引きして在庫を**計算**している。

こちらは**いま倉庫にある梱包そのもの**（``te_store_inventory``）を数える。

| | React 版 | この API |
| --- | --- | --- |
| 元 | ``te_store_transfer`` ほか 5 つの集計 | ``te_store_inventory`` 1 つ |
| 1 行 | 製造NO × 倉庫 | 製造NO 1 本 |
| 工場の重量 | 生産・受入・投入・出荷・調整から計算 | 梱包重量の足し算 |
| 列数 | 16 | 7 |

**どちらも結果は一致するはず**（倉庫在庫情報は移動実績の積み上げで作られる）だが、
作り方が違うので、実データで突き合わせておくこと。
作り方を変えたのは、携帯端末の画面に 16 列は載らないためで、
``te_store_inventory.py`` をそのまま広げるほうが素直に済む。

### 第3工場・第2工場を横並びにする
``te_store_inventory`` は梱包 1 本が 1 行で、どの倉庫にあるかは ``store_no``。
製造NO でまとめ、``store_no`` ごとに重量を足し分けると、
**1 本のロットが第3工場と第2工場にどう分かれているか**が 1 行で見える。
"""
from __future__ import annotations

import datetime

from pydantic import BaseModel, Field


class LotBulkTeaStockRow(BaseModel):
    """ロット別仕上茶在庫 1 件（＝製造NO 1 本）。

    | 画面項目 | ここでの名前 | 元の列 |
    | --- | --- | --- |
    | 製造NO | ``product_no`` | ``product_no`` |
    | 製造日 | ``work_date`` | ``work_date``（作業日） |
    | 仕上品NO | ``item_no`` | ``item_no`` |
    | 仕上品名 | ``item_name`` | ``item_name`` |
    | 製造名 | ``product_name`` | ``product_name`` |
    | 第3工場重量 | ``factory3_weight`` | ``store_no='3'`` の ``unit_weight`` の合計 |
    | 第2工場重量 | ``factory2_weight`` | ``store_no='2'`` の ``unit_weight`` の合計 |

    ### 「作業日」を「製造日」として出す
    列の名前は ``work_date``（作業日）だが、画面には **製造日**として出す。
    ``te_store_inventory.py``（第２工場仕上茶ロット確認）も同じ読み替えをしている。
    サーバー側は DB の列名のまま返し、**言い換えは呼び元の画面で行う**。

    ### 重量が 0 の工場も 0 で返す
    第2工場にしか無いロットでも ``factory3_weight`` は省略せず ``0.0`` を返す。
    「0 なのか、項目そのものが無いのか」を呼び元に判断させないため。
    """

    product_no: int = Field(description="製造NO")
    work_date: datetime.date | None = Field(default=None, description="製造日（DB の作業日）")
    item_no: int = Field(description="仕上品NO")
    item_name: str = Field(description="仕上品名")
    product_name: str | None = Field(default=None, description="製造名。DB で NULL 可")
    factory3_weight: float = Field(description="第3工場にある梱包重量の合計（Kg）")
    factory2_weight: float = Field(description="第2工場にある梱包重量の合計（Kg）")


class LotBulkTeaStockListResponse(BaseModel):
    """ロット別仕上茶在庫一覧の取得結果。

    形は :class:`app.schemas.package_report_result.PackageReportResultResponse` と
    そろえてある。呼び元が「上限で切られたのか、ちょうど上限ぴったりだったのか」を
    区別できるよう、全件数も一緒に返す。

    **[total] は製造NO の数**（梱包の数ではない）。一覧の 1 行が製造NO 1 本なので、
    画面に出る件数とそろう。
    """

    total: int = Field(description="条件に合う製造NO の数。上限で切る前の数")
    limit: int = Field(description="このとき使った上限")
    truncated: bool = Field(description="上限で切られたか。true なら表示が一部である")
    rows: list[LotBulkTeaStockRow] = Field(
        description="仕上品NO・製造NO の昇順。最大 limit 件",
    )

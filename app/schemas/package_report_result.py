"""パッケージ製造実績の応答スキーマ。

元になったのは ``D:\\kotlin\\te_package_base_new.sql``（パッケージ基本情報）。
**1 行＝パッケージ品 1 本**で、結合するテーブルは無い。

``te_lot_use_item`` と ``te_lot_base_new`` を結合している
:mod:`app.schemas.factory2_product_result`（第２工場製造実績）とは、
そこだけが大きく違う。
"""
from __future__ import annotations

import datetime

from pydantic import BaseModel, Field


class PackageLotPartInfo(BaseModel):
    """使用部品 1 件。``te_package_base_new.lot_part_info``（jsonb）の配列の要素。

    | 画面項目 | ここでの名前 |
    | --- | --- |
    | ロット | ``part_lot_no`` |
    | 出庫数量 | ``out_quantity`` |
    | 使用数量 | ``use_quantity`` |
    | 使用残 | ``rem_quantity`` |

    React 版（``react_src/src/domain/packageReportEntities.ts`` の
    ``TePackageLotPartInfo``）と同じ綴りにしてある。**同じ JSON を
    Web と Android の両方が読むので、名前を変えてはいけない。**

    数量は 3 つとも省略され得る（登録の途中で入っていないことがある）。
    """

    part_lot_no: int = Field(description="部品ロットNO")
    out_quantity: float | None = Field(default=None, description="出庫数量（Kg）")
    use_quantity: float | None = Field(default=None, description="使用数量（Kg）")
    rem_quantity: float | None = Field(default=None, description="使用残（Kg）")


class PackageReportResultRow(BaseModel):
    """パッケージ製造実績 1 件。``te_package_base_new`` 1 行をそのまま写したもの。

    | 画面項目 | ここでの名前 | DB の列 |
    | --- | --- | --- |
    | 製造No | ``product_no`` | ``product_no`` |
    | ロット状態 | ``lot_status`` | ``lot_status`` |
    | 有機区分 | ``organic_class`` | ``organic_class`` |
    | 商品No | ``item_no`` | ``item_no`` |
    | 製造名 | ``product_name`` | ``product_name`` |
    | 作業日 | ``work_date`` | ``work_date`` |
    | 生産量 | ``complete_quantity`` | ``complete_quantity`` |
    | 保管サンプル | ``sample_quantity`` | ``sample_quantity`` |
    | 不良数 | ``fail_quantity`` | ``fail_quantity`` |
    | 使用茶No | ``use_tea_no`` | ``use_tea_no`` |
    | 原料名 | ``part_name`` | ``part_name`` |
    | 摘要 | ``remarks`` | ``remarks`` |
    | 使用部品情報 | ``lot_part_info`` | ``lot_part_info``（jsonb） |

    ### 使用部品情報を一緒に返している理由
    呼び元（Android アプリ）は一覧を出したあと、行を押すと使用部品を出す。
    そのとき**サーバーに問い合わせ直さない**。1 行あたり多くて 3 件しかなく、
    別の API にすると「一覧は出たのに部品だけ出ない」状態が起こり得るため、
    初めから一緒に持たせている。

    区分（ロット状態・有機区分）は**コードのまま返す**。名称への読み替えは
    呼び元で行う。理由は :mod:`app.schemas.factory2_product_result` と同じで、
    区分が増えるたびにサーバーとアプリの両方を入れ替えずに済むようにするため。
    """

    product_no: int = Field(description="製造NO")
    lot_status: str = Field(description="ロット状態（1 仕掛 / 4 測定 / 2 完了 / 3 確定）")
    organic_class: str = Field(description="有機区分（A 有機 / B 無農薬 / C 一般茶）")
    item_no: int = Field(description="商品NO")
    product_name: str = Field(description="製造名")
    work_date: datetime.date | None = Field(default=None, description="作業日")
    complete_quantity: int = Field(description="生産量")
    sample_quantity: int = Field(description="保管サンプル")
    fail_quantity: int = Field(description="不良数")
    use_tea_no: int | None = Field(default=None, description="使用茶NO。DB で NULL 可")
    part_name: str | None = Field(default=None, description="原料名。DB で NULL 可")
    remarks: str | None = Field(default=None, description="摘要。DB で NULL 可")
    lot_part_info: list[PackageLotPartInfo] = Field(
        default_factory=list,
        description="使用部品情報。DB が NULL のときは空配列",
    )


class PackageReportResultResponse(BaseModel):
    """パッケージ製造実績の検索結果。

    形は :class:`app.schemas.factory2_product_result.Factory2ProductResultResponse`
    とそろえてある。呼び元が「上限で切られたのか、ちょうど上限ぴったりだったのか」を
    区別できるよう、全件数も一緒に返す。
    """

    total: int = Field(description="条件に合う全件数。上限で切る前の数")
    limit: int = Field(description="このとき使った上限")
    truncated: bool = Field(description="上限で切られたか。true なら条件を絞る必要がある")
    rows: list[PackageReportResultRow] = Field(description="製造NO の昇順。最大 limit 件")

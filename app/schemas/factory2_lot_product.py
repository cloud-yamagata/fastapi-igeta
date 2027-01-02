"""第2工場ロット製造指示 API スキーマ（製造 ＞ 第2工場ロット製造指示。Android アプリ）。

仕様は ``D:\\kotlin\\第2工場ロット製造指示.txt``。

### この画面がすること
```
①【A】絞り込み（工程・製造No・通称名の一部。すべて任意）で在庫を出す
②【B】作る仕上茶を決める（商品ZOOM で通称名、茶区分・年度・回数・生産日・工程）
③ 使う梱包にチェックを入れる（件数の上限なし）
④ 登録する
```

① は ``GET /lot_inventory``、② の商品ZOOM は既にある ``GET /tr_item/``。
④ だけが ``POST /factory2_lot_product/register``。

### ``factory2_lot_manufacture`` との違い

| | ``factory2_lot_manufacture`` | ここ（``factory2_lot_product``） |
| --- | --- | --- |
| 画面 | 第2工場ロット製造登録（React） | 第2工場ロット製造指示（Android） |
| いつ | 作ったあと／作る前どちらも | 作る**前**（指示） |
| 使用部品 | 投入量を手で打つ | **梱包を選ぶ**。量は選んだ梱包重量の総和 |
| 在庫 | 触らない | ``te_lot_inventory`` を 2（使用予約）にする |

**どちらも ``te_lot_base_new`` に行を足すが、別の工程。**

### ファイル名について
``app/schemas/<テーブル名>.py`` ではないので、
``scripts/gen_entities_from_tsv.py`` に上書きされない。
"""
from __future__ import annotations

import datetime

from pydantic import BaseModel, Field

#: 工程分類 → 製造NO を採番する番号表の名前。
#:
#: 製造NO は**工程ごと**に採番するので、工程が違えば同じ番号が出る。
PROCESS_TYPE_NAMES: dict[str, str] = {
    "01": "荒茶原料",
    "02": "荒茶配合",
    "03": "仕上",
    "04": "火入",
    "05": "仕上配合",
}

#: 有機区分。``A`` のとき、工程 02/05 なら格付NO を採番する。
ORGANIC_CLASSES = ("A", "B", "C")


class Factory2LotUnitRef(BaseModel):
    """投入する梱包 1 本の指定。

    ``te_lot_inventory`` の主キー ``(process_type, product_no, unit_seq)`` そのもの。

    **工程分類も必ず要る。** 製造NO は工程ごとに採番するので、
    工程をまたぐと重複し、製造NO だけでは 1 本に決まらない。

    重量を送らせていないのは、**重量はサーバーが DB から読む**ため。
    画面から送らせると、一覧を出してから押すまでの間に
    在庫が書き換わった場合に食い違う。
    """

    process_type: str = Field(..., min_length=1, description="使う梱包の工程分類 01/02/03/04")
    product_no: int = Field(..., gt=0, description="使う梱包の製造NO")
    unit_seq: int = Field(..., ge=0, description="梱包連番")


class Factory2LotProductRequest(BaseModel):
    """④ 登録で送る中身。

    Attributes:
        process_type:  **作るロットの**工程分類。製造NO の採番表が変わるので必須
        item_no:       通称名（作る仕上茶）の商品NO。商品名はサーバーが引き直す
        organic_class: 茶区分 A/B/C
        make_year:     年度（``26`` など）
        count:         回数
        lot_name:      ロット名。省略すると**商品名**（通称名）
        remarks:       摘要
        units:         使う梱包。**1 本以上**。同じ梱包が重なっていても構わない
        work_date:     生産日。省略すると**サーバーの今日**。
                       端末の時計がずれていても日付が狂わないよう、アプリは送らない

    ### 商品名を送らせていない理由
    画面は商品ZOOM で引いた名前を持っているが、**送らせない**。
    送らせると、商品を選び直したあとに古い名前のまま登録される経路ができてしまう。
    サーバーが ``item_no`` から引き直せば、画面に出ていたものと必ず同じになる。

    ### 投入量を送らせていない理由
    投入量は「選んだ梱包の梱包重量の総和」と決まっている（仕様 1-1 ①）。
    画面で計算した値を送らせると、サーバーが在庫から読んだ値とずれる余地ができる。
    """

    process_type: str = Field(..., description="作るロットの工程分類 02/03/04/05")
    item_no: int = Field(..., gt=0, description="商品NO（通称名）")
    organic_class: str = Field(default="C", description="茶区分 A:有機茶 B:無農薬 C:一般茶")
    make_year: str | None = Field(default=None, description="年度")
    count: str | None = Field(default=None, description="回数")
    lot_name: str | None = Field(default=None, description="ロット名。未指定なら商品名")
    remarks: str | None = Field(default=None, description="摘要")
    units: list[Factory2LotUnitRef] = Field(
        ...,
        min_length=1,
        description="使う梱包（1 本以上）。件数の上限は無し",
    )
    work_date: datetime.date | None = Field(
        default=None,
        description="生産日。未指定ならサーバーの今日",
    )


class Factory2LotUsedPart(BaseModel):
    """③ 子ロットごとに畳んだ使用部品 1 行。

    ``te_lot_base_new.lot_part_info``（jsonb）に書くのと同じ内容。
    画面が自分で畳んだ結果と見比べられるよう、応答にも入れてある。
    """

    part_lot_no: int = Field(..., description="子のロットNO")
    product_no: int = Field(..., description="子の製造NO（画面に出る番号）")
    process_type: str = Field(..., description="子の工程分類")
    lot_name: str = Field(..., description="子のロット名")
    unit_count: int = Field(..., description="使った梱包の本数")
    use_quantity: float = Field(..., description="投入量(Kg)＝梱包重量の合計")


class Factory2LotProductResponse(BaseModel):
    """④ 登録の結果。

    ``product_no`` は**工程別の番号表で採番した製造NO**、
    ``lot_no`` は ``te_lot_base_new`` の serial で採番したロットNO。
    画面はこの 2 つを「登録しました」と出す。
    """

    ok: bool = True
    lot_no: int = Field(..., description="採番されたロットNO")
    product_no: int = Field(..., description="採番された製造NO")
    grade_no: int | None = Field(
        default=None,
        description="採番された格付NO。有機区分 A かつ工程 02/05 のときだけ",
    )
    process_type: str
    item_no: int
    item_name: str = Field(..., description="通称名（商品名）")
    lot_name: str
    organic_class: str
    lot_status: str = Field(..., description="ロット状態。指示の時点では 1（仕掛）")
    work_date: datetime.date
    unit_count: int = Field(..., description="使った梱包の総本数")
    total_weight: float = Field(..., description="投入量の合計(Kg)")
    parts: list[Factory2LotUsedPart] = Field(
        ...,
        description="子ロットごとの内訳。件数の上限は無し",
    )

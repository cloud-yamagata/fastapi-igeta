"""パッケージロット指示 API スキーマ（製造 ＞ パッケージロット指示。Android アプリ）。

仕様は ``D:\\kotlin\\パッケージロット投入指示.txt``。

### この画面がすること
```
① 商品NO を決める（手入力 / 商品ZOOM）
② 商品原料対照表（tr_item_bom）から使用茶NO（原料茶NO）を引く
③ 使用茶NO・使用茶名を出す
④ 第３工場にある、その使用茶の梱包を一覧に出す（チェックBox 付き）
⑤ チェックした梱包を製造NO ごとに畳む（**最大 3 ロット**）
⑥ 登録する
```

②③④ は ``GET /package_lot_product/use_tea/{item_no}`` と、
既にある ``GET /te_store_inventory/by_item/{item_no}`` の 2 本でまかなう。
⑥ だけが ``POST /package_lot_product/register``。

### 一覧の口を新しく作っていない理由
④ の一覧は「ある仕上品の在庫を倉庫と状態で絞って並べる」だけで、
仕上茶集計の画面が使っている ``te_store_inventory/by_item`` と**同じ**。
同じ一覧を 2 つの口から取れるようにすると、
片方だけ直したときに画面ごとに見える在庫が変わってしまう。

### ファイル名について
``app/schemas/<テーブル名>.py`` ではないので、
``scripts/gen_entities_from_tsv.py`` に上書きされない。

### 似た名前の ``package_lot_manufacture`` との違い

| | ``package_lot_manufacture`` | ここ（``package_lot_product``） |
| --- | --- | --- |
| 画面 | パッケージ製造報告書登録（React） | パッケージロット指示（Android） |
| いつ | 製造が**終わった**あと | 製造を**始める**とき |
| 入力 | 生産量・温湿度・点検チェックなど | 使う仕上茶の梱包を選ぶだけ |
| 在庫 | ``te_store_transfer`` に出庫を書く | ``te_store_inventory`` の状態を 1 にする |

**どちらも ``te_package_base_new`` に行を足すが、別の工程。**
一方に寄せると、もう一方の画面で入力できない列が出てしまうため分けてある。
"""
from __future__ import annotations

import datetime

from pydantic import BaseModel, Field

#: 1 回の指示で使える製造NO（ロット）の上限。仕様「一覧のＭＡＸは3」。
#:
#: **値はここだけに書く。** 画面側（Android）にも同じ上限があるが、
#: 押せてしまったときに止めるのはサーバーの仕事。
MAX_USE_LOTS = 3


class UseTeaInfoResponse(BaseModel):
    """②③ 商品NO から決まった使用茶の情報。

    ``item_name`` と ``organic_class`` も返しているのは、
    登録のときにサーバーが ``te_package_base_new`` へ書く値を、
    **押す前に画面でも見せられる**ようにするため。
    画面から送り返させてはいない（送らせると画面ごとに値が食い違う）。
    """

    item_no: int = Field(..., description="商品NO（製造する商品）")
    item_name: str = Field(..., description="商品名")
    organic_class: str = Field(..., description="有機区分")
    use_tea_no: int = Field(..., description="使用茶NO（＝原料茶NO）")
    use_tea_name: str = Field(..., description="使用茶名")


class PackageLotUnitRef(BaseModel):
    """投入する梱包 1 本の指定。

    ``te_store_inventory`` の主キー ``(product_no, unit_seq)`` そのもの。
    重量を送らせていないのは、**重量はサーバーが DB から読む**ため。
    画面から送らせると、一覧を出してから押すまでに
    他の端末が小分けした場合に食い違う。
    """

    product_no: int = Field(..., gt=0, description="製造NO")
    unit_seq: int = Field(..., ge=0, description="梱包連番")


class PackageLotProductRequest(BaseModel):
    """⑥ 登録で送る中身。

    Attributes:
        item_no:   製造する商品NO。使用茶NO はサーバーが ``tr_item_bom`` から引き直す
        units:     投入する梱包。**1 本以上**。同じ梱包が重なっていても構わない
        work_date: 作業日。省略すると**サーバーの今日**。
                   端末の時計がずれていても日付が狂わないよう、アプリは送らない

    ### 使用茶NO を送らせていない理由
    画面は ``use_tea`` で引いた値を持っているが、**送らせない**。
    送らせると、商品を選び直したあとに古い使用茶NO のまま登録される
    経路ができてしまう。サーバーが ``item_no`` から引き直せば、
    画面に出ていたものと必ず同じになる。
    """

    item_no: int = Field(..., gt=0, description="商品NO")
    units: list[PackageLotUnitRef] = Field(
        ...,
        min_length=1,
        description="投入する梱包（1 本以上）",
    )
    work_date: datetime.date | None = Field(
        default=None,
        description="作業日。未指定ならサーバーの今日",
    )


class PackageLotUsedLot(BaseModel):
    """⑤ 製造NO ごとに畳んだ使用茶 1 行。

    ``te_package_base_new.lot_part_info``（jsonb）に書くのと同じ内容。
    画面が自分で畳んだ結果と見比べられるよう、応答にも入れてある。
    """

    product_no: int = Field(..., description="製造NO（仕上茶のロット）")
    unit_count: int = Field(..., description="投入した梱包の本数")
    weight: float = Field(..., description="投入した梱包重量の合計")


class PackageLotProductResponse(BaseModel):
    """⑥ 登録の結果。

    ``product_no`` は **``package_no`` で採番したパッケージの製造NO**で、
    要求に入っていた仕上茶の製造NO とは別もの。
    画面はこれを「登録しました（製造NO ○○）」と出す。
    """

    ok: bool = True
    product_no: int = Field(..., description="採番されたパッケージの製造NO")
    item_no: int
    item_name: str
    organic_class: str
    lot_status: str = Field(..., description="ロット状態。指示の時点では 1（仕掛）")
    work_date: datetime.date
    use_tea_no: int
    use_tea_name: str
    unit_count: int = Field(..., description="投入した梱包の総本数")
    total_weight: float = Field(..., description="投入した梱包重量の合計")
    lots: list[PackageLotUsedLot] = Field(
        ...,
        description=f"製造NO ごとの内訳。最大 {MAX_USE_LOTS} 行",
    )

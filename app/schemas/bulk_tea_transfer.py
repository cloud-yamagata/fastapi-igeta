"""仕上茶の在庫移動 API スキーマ（在庫移動 ＞ 仕上茶受入／仕上茶返品。Android アプリ）。

仕上茶の梱包を、**梱包 1 本ずつ**第２工場と第３工場のあいだで移す。

| 向き | 移動元 | 移動先 | 画面 |
| --- | --- | --- | --- |
| ``receive`` | 第２工場（``2``） | 第３工場（``3``） | 仕上茶受入 |
| ``return``  | 第３工場（``3``） | 第２工場（``2``） | 仕上茶返品 |

### 向きを本文で受け取っていない理由
向きは**道筋（URL）で決める**（``/bulk_tea_transfer/receive`` と
``/bulk_tea_transfer/return``）。本文に入れると、受入のつもりで送った要求が
1 文字違いで返品になりうる。在庫が動く操作なので、取り違えようのない形にしてある。
そのため ``transfer_type`` や ``reason`` もアプリからは送らせない
（値を決めるのはサーバーの仕事。``bulk_tea_transfer_service`` の表に書いてある）。

### WPF の PartsReceive（``app/schemas/parts_receive.py``）との違い

| | PartsReceive（仕上品受入） | ここ（仕上茶受入／返品） |
| --- | --- | --- |
| 動かす単位 | 重量（``transfer_quantity``） | **梱包 1 本**（``unit_seq``） |
| 書くテーブル | ``te_store_transfer`` + ``te_store_transfer_fa2`` | ``te_store_inventory`` + ``te_store_history`` |
| 在庫の持ち方 | 入出庫を足し引きして求める | ``te_store_inventory.store_no`` が現在値 |

**同じ「受入」でも別の仕組み。**どちらかに寄せると、
もう一方の画面の在庫数が合わなくなるため、分けたままにしてある。
"""
from __future__ import annotations

import datetime

from pydantic import BaseModel, Field


class BulkTeaTransferRequest(BaseModel):
    """動かす梱包の指定。受入と返品で同じ形。

    Attributes:
        product_no:    製造NO
        unit_seqs:     動かす梱包連番。**1 本以上**。同じ値が重なっていても構わない
                       （サーバー側で重複を取り除く）
        transfer_date: 移動日。省略すると**サーバーの今日**を使う。
                       端末の時計がずれていても履歴の日付が狂わないよう、
                       アプリは通常これを送らない
    """

    product_no: int = Field(..., gt=0, description="製造NO")
    unit_seqs: list[int] = Field(..., min_length=1, description="動かす梱包連番（1 本以上）")
    transfer_date: datetime.date | None = Field(
        default=None,
        description="移動日。未指定ならサーバーの今日",
    )


class BulkTeaTransferResponse(BaseModel):
    """在庫移動の結果。

    ``unit_seqs`` には**実際に動かした**梱包連番が昇順で入る。
    要求と同じ本数が返ることを呼び元が確かめられるようにしてある
    （1 本でも動かせなければ全体を失敗にするので、本来は必ず一致する）。

    ``direction`` を返しているのは、ログや通信の記録を後から見たときに
    受入と返品を取り違えないようにするため。
    """

    ok: bool = True
    direction: str = Field(..., description="向き。receive か return")
    product_no: int
    store_no: str = Field(..., description="移動**先**の倉庫NO")
    transfer_date: datetime.date
    moved: int = Field(..., description="動かした梱包の本数")
    unit_seqs: list[int] = Field(..., description="動かした梱包連番（昇順）")

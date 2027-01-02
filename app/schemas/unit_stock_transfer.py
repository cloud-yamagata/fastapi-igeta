"""梱包在庫移動実績の応答スキーマ。

Android アプリ（TeaBlendMobile）の「在庫確認 ＞ 梱包在庫移動実績」が使う。

### 元は ``te_store_history``（倉庫在庫移動履歴）
``te_store_inventory`` が「いま、どの梱包がどの倉庫にあるか」の**現在値**、
``te_store_history`` が「いつ、どの梱包が、どこへ、なぜ動いたか」の**履歴**。
この画面は後者を並べる。

| | 仕上茶ロット確認など | この API |
| --- | --- | --- |
| 元 | ``te_store_inventory`` | ``te_store_history`` |
| 1 行 | 梱包 1 本の**いま** | 梱包 1 本が動いた**1 回** |
| 同じ梱包 | 必ず 1 行 | 動いた回数だけ行がある |

### 倉庫在庫情報を外側で繋いでいる
``te_store_history`` には**仕上品NO も梱包重量も入っていない**。
履歴は「どの梱包が動いたか」だけを持ち、品物の素性は
``te_store_inventory``（主キーは ``(product_no, unit_seq)``）側にあるため。

そこで ``(製造NO, 梱包連番)`` で**外部結合**して、
仕上品NO・仕上品名・製造名・梱包重量を一緒に返している。

**外部結合（LEFT OUTER JOIN）にしてあるのが肝。** 倉庫在庫情報の行が
消えていても履歴の行は残したい。実績は「動いた事実」の記録なので、
品物の素性が引けないからといって**行ごと消えてはいけない**。
引けなかった列は ``null`` で返し、画面が `-` と出す。

### 仕上茶ZOOM で絞るときだけ、結合が条件になる
``item_no`` を指定すると、倉庫在庫情報の行が引けない履歴は落ちる
（結合先が ``null`` なので条件に合わない）。これは仕様どおりで、
「この仕上茶の移動だけ見たい」という指定に対し、
品物の分からない行を混ぜるほうが紛らわしい。
"""
from __future__ import annotations

import datetime

from pydantic import BaseModel, Field


class UnitStockTransferRow(BaseModel):
    """梱包在庫移動実績 1 件（＝梱包 1 本が動いた 1 回）。

    | 画面項目 | ここでの名前 | 元の列 |
    | --- | --- | --- |
    | 履歴NO | ``history_no`` | ``te_store_history.history_no`` |
    | 移動日 | ``transfer_date`` | ``te_store_history.transfer_date`` |
    | 製造NO | ``product_no`` | ``te_store_history.product_no`` |
    | 梱包連番 | ``unit_seq`` | ``te_store_history.unit_seq`` |
    | 倉庫NO | ``store_no`` | ``te_store_history.store_no``（移動**先**） |
    | 移動種別 | ``transfer_type`` | ``te_store_history.transfer_type`` |
    | 事由 | ``reason`` | ``te_store_history.reason`` |
    | 摘要 | ``remarks`` | ``te_store_history.remarks`` |
    | 梱包重量 | ``unit_weight`` | ``te_store_inventory.unit_weight`` |
    | 仕上品NO | ``item_no`` | ``te_store_inventory.item_no`` |
    | 仕上品名 | ``item_name`` | ``te_store_inventory.item_name`` |
    | 製造名 | ``product_name`` | ``te_store_inventory.product_name`` |

    ### 倉庫NO は「移動先」
    ``te_store_history.store_no`` には**動いた先**の倉庫NO が入る
    （``app/services/bulk_tea_transfer_service.py`` の表）。
    移動元は持っていないので、この API も返さない。

    ### コードは名前に直さず、そのまま返す
    移動種別（``1`` / ``2`` / ``3`` / ``4``）も倉庫NO（``2`` / ``3``）も、
    **コードのまま**返している。名前を付けるのは呼び元（アプリ）の仕事で、
    区分を 1 つ増やすのにサーバーまで入れ替えずに済む。
    ``te_store_inventory.py``（製造種別）と同じ考え方で、
    アプリ側の名前は ``data/TransferTypes.kt`` と ``data/StoreNo.kt`` にある。

    ### 倉庫在庫情報から来る 4 つは ``null`` になり得る
    外部結合なので、その梱包の行が消えていれば ``null`` で返る。
    0 や空文字に潰していないのは、「重量 0」と「重量が分からない」を
    呼び元が区別できるようにするため。
    """

    history_no: int = Field(description="履歴NO。DB が採番した通し番号")
    transfer_date: datetime.date = Field(description="移動日")
    product_no: int = Field(description="製造NO")
    unit_seq: int = Field(description="梱包連番")
    store_no: str = Field(description="倉庫NO。移動**先**。1 文字のコード")
    transfer_type: str = Field(description="移動種別。1 文字のコード。名前は呼び元で付ける")
    reason: str | None = Field(default=None, description="事由。DB で NULL 可")
    remarks: str | None = Field(default=None, description="摘要。DB で NULL 可")
    unit_weight: float | None = Field(
        default=None,
        description="梱包重量（Kg）。倉庫在庫情報が引けなければ null",
    )
    item_no: int | None = Field(
        default=None,
        description="仕上品NO。倉庫在庫情報が引けなければ null",
    )
    item_name: str | None = Field(
        default=None,
        description="仕上品名。倉庫在庫情報が引けなければ null",
    )
    product_name: str | None = Field(
        default=None,
        description="製造名。倉庫在庫情報が引けなければ null",
    )


class UnitStockTransferResponse(BaseModel):
    """梱包在庫移動実績の取得結果。

    形は :class:`app.schemas.lot_bulk_tea_stock_list.LotBulkTeaStockListResponse` と
    そろえてある。呼び元が「上限で切られたのか、ちょうど上限ぴったりだったのか」を
    区別できるよう、全件数も一緒に返す。

    **[total] は履歴の行数**。一覧の 1 行が履歴 1 件なので、画面に出る件数とそろう。
    """

    total: int = Field(description="条件に合う履歴の件数。上限で切る前の数")
    limit: int = Field(description="このとき使った上限")
    truncated: bool = Field(description="上限で切られたか。true なら表示が一部である")
    rows: list[UnitStockTransferRow] = Field(
        description="移動日 → 製造NO → 梱包連番 → 履歴NO の昇順。最大 limit 件",
    )

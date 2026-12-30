"""仕上茶の在庫移動（在庫移動 ＞ 仕上茶受入／仕上茶返品）。

仕上茶の梱包を第２工場と第３工場のあいだで移す。
**梱包 1 本（``te_store_inventory`` の 1 行）が移動の単位。**

### 向きごとの決めごと

向きが違うだけで手順は同じなので、違いは [RULES] の表だけに書いてある。
値を直すときはこの表を直す。処理のほうを読まなくてよいようにするため。

| 向き | 移動元 | 移動先 | ``transfer_type`` | ``reason`` |
| --- | --- | --- | --- | --- |
| ``receive``（受入） | ``2`` 第２工場 | ``3`` 第３工場 | ``2`` | 第３工場受入 |
| ``return``（返品）  | ``3`` 第３工場 | ``2`` 第２工場 | ``3`` | 第２工場返品 |

### 1 回の移動で書くもの

| テーブル | 何をするか |
| --- | --- |
| ``te_store_inventory`` | 該当行の ``store_no`` を**移動先**に変える（現在値の書き換え） |
| ``te_store_history``   | 行を足す（``transfer_type`` / ``reason`` / ``store_no`` は上の表） |

**両方を同じトランザクションで書く。**片方だけ書けた状態になると、
在庫の現在値と履歴が食い違って追えなくなる。

### 全部通るか、1 本も動かさないか
指定された梱包のうち 1 本でも条件に合わなければ、**何も書かずにエラー**にする。
一部だけ動くと、画面に出ている本数と実際に動いた本数が合わず、
使う人が「もう一度押すべきか」を判断できないため。
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass
from enum import Enum

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.entities.te_store_history.repository import TeStoreHistoryRepository
from app.entities.te_store_inventory.model import TeStoreInventory

# --- 業務上の決めごと。値はここだけに書く ---

#: 第２工場の倉庫NO
STORE_NO_FACTORY2 = "2"

#: 第３工場の倉庫NO
STORE_NO_FACTORY3 = "3"

#: 在庫あり。これ以外の状態の梱包は動かさない
STATUS_IN_STOCK = "0"


class TransferDirection(str, Enum):
    """移動の向き。道筋（URL）の末尾がそのまま入る。"""

    RECEIVE = "receive"
    RETURN = "return"


@dataclass(frozen=True)
class TransferRule:
    """向き 1 つぶんの決めごと。

    Attributes:
        from_store_no:   移動元の倉庫NO。ここに無い梱包は動かさない
        to_store_no:     移動先の倉庫NO。履歴の ``store_no`` にもこの値を入れる
        transfer_type:   履歴の移動種別。仕様で決まっている 1 文字
        reason:          履歴の事由。仕様どおりの文言（**全角の「２」「３」**）
        from_store_name: 失敗の文面に出す移動元の呼び名
        done_word:       失敗の文面に出す「すでに○○」の○○
    """

    from_store_no: str
    to_store_no: str
    transfer_type: str
    reason: str
    from_store_name: str
    done_word: str


#: 向きごとの決めごと。**値を直すならここだけ。**
RULES: dict[TransferDirection, TransferRule] = {
    TransferDirection.RECEIVE: TransferRule(
        from_store_no=STORE_NO_FACTORY2,
        to_store_no=STORE_NO_FACTORY3,
        transfer_type="2",
        reason="第３工場受入",
        from_store_name="第２工場",
        done_word="受入済み",
    ),
    TransferDirection.RETURN: TransferRule(
        from_store_no=STORE_NO_FACTORY3,
        to_store_no=STORE_NO_FACTORY2,
        transfer_type="3",
        reason="第２工場返品",
        from_store_name="第３工場",
        done_word="返品済み",
    ),
}


def transfer_bulk_tea(
    session: Session,
    *,
    direction: TransferDirection,
    product_no: int,
    unit_seqs: list[int],
    transfer_date: datetime.date | None = None,
) -> tuple[list[int], datetime.date, TransferRule]:
    """指定された梱包を、向きに従って別の工場へ移す。

    Args:
        direction:     向き（受入 / 返品）
        product_no:    製造NO
        unit_seqs:     動かす梱包連番。重複していても 1 本として扱う
        transfer_date: 移動日。``None`` ならサーバーの今日

    Returns:
        ``(実際に動かした梱包連番（昇順）, 使った移動日, 使った決めごと)``

    Raises:
        HTTPException:
            * 400 … 梱包連番が 1 本も指定されていない
            * 404 … その製造NO・梱包連番の在庫が無い
            * 409 … 移動元の工場に無い、または在庫ありでない（すでに動かした場合を含む）
    """
    rule = RULES[direction]

    wanted = sorted(set(unit_seqs))
    if not wanted:
        raise HTTPException(status_code=400, detail="動かす梱包が指定されていません")

    day = transfer_date or datetime.date.today()

    try:
        # ★ 取り出すときに行を押さえる（SELECT ... FOR UPDATE）。
        #    2 台の端末が同じ梱包を同時に動かそうとしても、
        #    後から来たほうは前の commit を待ってから読み直すので、
        #    「どちらも成功したのに 1 回しか動いていない」が起きない。
        #    SQLite には FOR UPDATE が無いが、SQLAlchemy が黙って省くので
        #    手元の検証（メモリDB）でもそのまま動く。
        rows = list(
            session.scalars(
                select(TeStoreInventory)
                .where(
                    TeStoreInventory.product_no == product_no,
                    TeStoreInventory.unit_seq.in_(wanted),
                )
                .order_by(TeStoreInventory.unit_seq)
                .with_for_update()
            ).all()
        )

        found = {row.unit_seq for row in rows}
        missing = [seq for seq in wanted if seq not in found]
        if missing:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"在庫が見つかりません: 製造NO {product_no} / "
                    f"梱包連番 {_join(missing)}"
                ),
            )

        # 倉庫NO と状態を**ここで**確かめる。画面側でも絞っているが、
        # 一覧を出してからボタンを押すまでに他の端末が動かしているかもしれない。
        not_in_source = [r.unit_seq for r in rows if r.store_no != rule.from_store_no]
        if not_in_source:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"{rule.from_store_name}にありません"
                    f"（すでに{rule.done_word}の可能性）: "
                    f"製造NO {product_no} / 梱包連番 {_join(not_in_source)}"
                ),
            )

        not_in_stock = [r.unit_seq for r in rows if r.status != STATUS_IN_STOCK]
        if not_in_stock:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"在庫ありの状態ではありません: 製造NO {product_no} / "
                    f"梱包連番 {_join(not_in_stock)}"
                ),
            )

        for row in rows:
            # ① 在庫の現在値を移動先の倉庫に書き換える
            row.store_no = rule.to_store_no
            # ② 履歴を足す。history_no は DB が採番するので渡さない
            TeStoreHistoryRepository.add(
                session,
                product_no=row.product_no,
                unit_seq=row.unit_seq,
                transfer_date=day,
                store_no=rule.to_store_no,
                transfer_type=rule.transfer_type,
                reason=rule.reason,
            )

        session.commit()
    except HTTPException:
        session.rollback()
        raise
    except Exception as exc:  # noqa: BLE001 - 想定外は 500 にまとめて返す
        session.rollback()
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return wanted, day, rule


def _join(seqs: list[int]) -> str:
    """梱包連番を画面に出せる形に並べる（``1, 2, 5``）。"""
    return ", ".join(str(s) for s in seqs)

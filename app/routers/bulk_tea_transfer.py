"""仕上茶の在庫移動 API（在庫移動 ＞ 仕上茶受入／仕上茶返品。Android アプリ）。

| 道筋 | 向き | 画面 |
| --- | --- | --- |
| ``POST /bulk_tea_transfer/receive`` | 第２工場 → 第３工場 | 仕上茶受入 |
| ``POST /bulk_tea_transfer/return``  | 第３工場 → 第２工場 | 仕上茶返品 |

### 向きを道筋で分けてある理由
本文に向きを入れると、受入のつもりで送った要求が 1 文字違いで返品になりうる。
在庫が動く操作なので、**道筋そのもので取り違えようのない形**にしてある。
中身の処理は ``bulk_tea_transfer_service`` の 1 本だけで、
違いは向きごとの表（``RULES``）に集めてある。

### 一覧は新しく作っていない
どちらの画面も「製造NO を入れて梱包を並べる」ところまで
仕上茶ロット確認と同じなので、一覧は既にある
``GET /te_store_inventory/{product_no}`` をそのまま使う。
倉庫NO と状態 ``0`` の絞り込みは画面側で行う。
**この道筋は書き込みだけを持つ。**

### ファイル名について
``app/routers/<テーブル名>.py`` は ``scripts/gen_entities_from_tsv.py`` が
自動生成・上書きする。テーブル名ではない名前にしてあるので上書きされない。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.deps import get_session
from app.schemas.bulk_tea_transfer import BulkTeaTransferRequest, BulkTeaTransferResponse
from app.services.bulk_tea_transfer_service import TransferDirection, transfer_bulk_tea

router = APIRouter(tags=["bulk_tea_transfer"])

# 末尾の `/` の有無どちらでも届くようにしておく。
# Android 側の baseUrl の付け方が変わっても 307 を挟まずに済む。
_RECEIVE_PATHS = ("/bulk_tea_transfer/receive", "/bulk_tea_transfer/receive/")
_RETURN_PATHS = ("/bulk_tea_transfer/return", "/bulk_tea_transfer/return/")


def _run(
    direction: TransferDirection,
    payload: BulkTeaTransferRequest,
    session: Session,
) -> BulkTeaTransferResponse:
    """向きを決めて移動を実行し、応答に組み直す。受入と返品で共通。"""
    unit_seqs, day, rule = transfer_bulk_tea(
        session,
        direction=direction,
        product_no=payload.product_no,
        unit_seqs=payload.unit_seqs,
        transfer_date=payload.transfer_date,
    )
    return BulkTeaTransferResponse(
        direction=direction.value,
        product_no=payload.product_no,
        store_no=rule.to_store_no,
        transfer_date=day,
        moved=len(unit_seqs),
        unit_seqs=unit_seqs,
    )


@router.post(_RECEIVE_PATHS[0], response_model=BulkTeaTransferResponse)
@router.post(_RECEIVE_PATHS[1], response_model=BulkTeaTransferResponse, include_in_schema=False)
def post_bulk_tea_receive(
    payload: BulkTeaTransferRequest,
    session: Session = Depends(get_session),
) -> BulkTeaTransferResponse:
    """指定された梱包を第２工場から第３工場へ受け入れる。

    書くもの: ``te_store_inventory.store_no`` → ``'3'`` /
    ``te_store_history``（``transfer_type='2'`` / ``reason='第３工場受入'``）

    | 条件 | HTTP | 本文 |
    | --- | --- | --- |
    | 成功 | 200 | 動かした本数と梱包連番 |
    | 梱包の指定が無い | 422 | FastAPI 既定のバリデーション形式（``min_length=1``） |
    | 在庫が無い | 404 | ``{"detail": "在庫が見つかりません: ..."}`` |
    | 第２工場に無い／在庫ありでない | 409 | ``{"detail": "第２工場にありません ..."}`` |

    **1 本でも条件に合わなければ、何も書かずに失敗する。**
    二度押ししたときは 2 回目が 409 になるので、
    画面は「すでに受入済み」として扱える。
    """
    return _run(TransferDirection.RECEIVE, payload, session)


@router.post(_RETURN_PATHS[0], response_model=BulkTeaTransferResponse)
@router.post(_RETURN_PATHS[1], response_model=BulkTeaTransferResponse, include_in_schema=False)
def post_bulk_tea_return(
    payload: BulkTeaTransferRequest,
    session: Session = Depends(get_session),
) -> BulkTeaTransferResponse:
    """指定された梱包を第３工場から第２工場へ返品する。

    受入の逆向き。書くもの: ``te_store_inventory.store_no`` → ``'2'`` /
    ``te_store_history``（``transfer_type='3'`` / ``reason='第２工場返品'``）

    | 条件 | HTTP | 本文 |
    | --- | --- | --- |
    | 成功 | 200 | 動かした本数と梱包連番 |
    | 梱包の指定が無い | 422 | FastAPI 既定のバリデーション形式（``min_length=1``） |
    | 在庫が無い | 404 | ``{"detail": "在庫が見つかりません: ..."}`` |
    | 第３工場に無い／在庫ありでない | 409 | ``{"detail": "第３工場にありません ..."}`` |

    **1 本でも条件に合わなければ、何も書かずに失敗する。**
    """
    return _run(TransferDirection.RETURN, payload, session)

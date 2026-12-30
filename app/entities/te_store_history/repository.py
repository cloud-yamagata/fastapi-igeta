"""te_store_history 参照・登録。"""
from __future__ import annotations

import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.entities.te_store_history.model import TeStoreHistory


class TeStoreHistoryRepository:
    @staticmethod
    def list_by_product_no(session: Session, product_no: int) -> list[TeStoreHistory]:
        """製造NO で履歴を引く。古い順。該当が無ければ空リスト。"""
        return list(
            session.scalars(
                select(TeStoreHistory)
                .where(TeStoreHistory.product_no == product_no)
                .order_by(TeStoreHistory.history_no)
            ).all()
        )

    @staticmethod
    def add(
        session: Session,
        *,
        product_no: int,
        unit_seq: int,
        transfer_date: datetime.date,
        store_no: str,
        transfer_type: str,
        reason: str | None = None,
        remarks: str | None = None,
    ) -> TeStoreHistory:
        """履歴を 1 件足す。**commit はしない。**

        在庫（``te_store_inventory``）の書き換えと同じトランザクションに
        収めたいので、commit は呼び元（サービス層）の仕事にしてある。

        ``history_no`` は DB が ``serial`` で採番するため渡さない。

        Args:
            store_no:      移動**先**の倉庫NO。1 文字
            transfer_type: 移動種別。1 文字。値を決めるのは呼び元
            reason:        事由。画面に出る日本語の文言。値を決めるのは呼び元
        """
        row = TeStoreHistory(
            product_no=product_no,
            unit_seq=unit_seq,
            transfer_date=transfer_date,
            store_no=store_no,
            transfer_type=transfer_type,
            reason=reason,
            remarks=remarks,
        )
        session.add(row)
        return row

"""te_store_inventory 参照。"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.entities.te_store_inventory.model import TeStoreInventory


class TeStoreInventoryRepository:
    @staticmethod
    def list_all(session: Session) -> list[TeStoreInventory]:
        return list(
            session.scalars(
                select(TeStoreInventory).order_by(
                    TeStoreInventory.product_no,
                    TeStoreInventory.unit_seq,
                )
            ).all()
        )

    @staticmethod
    def list_by_product_no(session: Session, product_no: int) -> list[TeStoreInventory]:
        """製造NO で検索する。梱包の数だけ行が返る。該当が無ければ空リスト。

        並びは梱包連番の昇順。バーコードやラベルから読んだ製造NO で引く用途のため、
        画面に出す順番をここで確定させておく。
        """
        return list(
            session.scalars(
                select(TeStoreInventory)
                .where(TeStoreInventory.product_no == product_no)
                .order_by(TeStoreInventory.unit_seq)
            ).all()
        )

    @staticmethod
    def list_by_item_no(
        session: Session,
        item_no: int,
        store_no: str | None = None,
        status: str | None = None,
    ) -> list[TeStoreInventory]:
        """仕上品NO（商品コード）で検索する。該当が無ければ空リスト。

        1 つの仕上品NO に複数の製造NO（ロット）がぶら下がり、
        さらに製造NO ごとに梱包の数だけ行がある。**まとめずにそのまま返す。**
        製造NO ごとの集計は呼び元の画面で行う。

        並びは ``(製造NO, 梱包連番)`` の昇順。製造NO ごとのまとまりが
        崩れないため、呼び元は並べ替えずに集計できる。

        Args:
            store_no: 倉庫NO。``None`` なら倉庫で絞らない
            status:   状態。``None`` なら状態で絞らない

        Note:
            絞り込みの**値**は呼び元が決める。この層は「条件があれば付ける」だけで、
            「第２工場は 2」のような業務の決めごとは持たない。
        """
        stmt = select(TeStoreInventory).where(TeStoreInventory.item_no == item_no)
        if store_no is not None:
            stmt = stmt.where(TeStoreInventory.store_no == store_no)
        if status is not None:
            stmt = stmt.where(TeStoreInventory.status == status)
        return list(
            session.scalars(
                stmt.order_by(TeStoreInventory.product_no, TeStoreInventory.unit_seq)
            ).all()
        )

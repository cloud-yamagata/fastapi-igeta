"""tr_sales_link_name 永続化アクセス。"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.entities.tr_sales_link_name.model import TrSalesLinkName


class TrSalesLinkNameRepository:
    @staticmethod
    def list_all(session: Session) -> list[TrSalesLinkName]:
        stmt = select(TrSalesLinkName).order_by(TrSalesLinkName.sales_item_name)
        return list(session.scalars(stmt).all())

    @staticmethod
    def get_by_pk(session: Session, sales_item_name: str) -> TrSalesLinkName | None:
        return session.get(TrSalesLinkName, sales_item_name)

    @staticmethod
    def create(session: Session, row: TrSalesLinkName) -> TrSalesLinkName:
        session.add(row)
        session.commit()
        session.refresh(row)
        return row

    @staticmethod
    def update(session: Session, row: TrSalesLinkName) -> TrSalesLinkName:
        session.add(row)
        session.commit()
        session.refresh(row)
        return row

    @staticmethod
    def delete_by_pk(session: Session, sales_item_name: str) -> bool:
        row = session.get(TrSalesLinkName, sales_item_name)
        if row is None:
            return False
        session.delete(row)
        session.commit()
        return True

    @staticmethod
    def build_exact_lookup(session: Session) -> dict[str, int]:
        exact: dict[str, int] = {}
        for row in TrSalesLinkNameRepository.list_all(session):
            name = (row.sales_item_name or "").strip()
            if name:
                exact[name] = row.item_no
        return exact

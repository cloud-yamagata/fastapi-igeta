"""te_lot_inventory 永続化アクセス。"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.entities.te_lot_inventory.model import TeLotInventory


class TeLotInventoryRepository:
    @staticmethod
    def list_all(session: Session) -> list[TeLotInventory]:
        return list(session.scalars(select(TeLotInventory)).all())

"""te_lot_base_new 永続化アクセス。"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.entities.te_lot_base_new.model import TeLotBaseNew


class TeLotBaseNewRepository:
    @staticmethod
    def list_all(session: Session) -> list[TeLotBaseNew]:
        return list(session.scalars(select(TeLotBaseNew)).all())

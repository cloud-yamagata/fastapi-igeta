"""te_lot_base API（React が読む旧テーブルの形）。

中身は ``te_lot_base_new`` から作る（``app/services/legacy_lot_service.py``）。
``scripts/gen_entities_from_tsv.py`` の ``handcrafted`` に入れてあり、上書きされない。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.deps import get_session
from app.services.legacy_lot_service import list_lot_base

router = APIRouter(tags=["te_lot_base"])


@router.get("/te_lot_base/", response_model=list[dict])
def list_te_lot_base(session: Session = Depends(get_session)) -> list[dict]:
    return list_lot_base(session)

"""第二工場ロット製造登録：登録・変更・削除・在庫確定 API。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.deps import get_session
from app.schemas.factory2_lot_manufacture import (
    Factory2LotConfirmStockRequest,
    Factory2LotConfirmStockResponse,
    Factory2LotCreateRequest,
    Factory2LotDeleteRequest,
    Factory2LotMutationResponse,
    Factory2LotUpdateRequest,
)
from app.services.factory2_lot_confirm_stock_service import confirm_factory2_lot_stock
from app.services.factory2_lot_manufacture_service import (
    create_factory2_lot,
    delete_factory2_lot,
    update_factory2_lot,
)

router = APIRouter(tags=["factory2_lot_manufacture"])


@router.post(
    "/factory2_lot_manufacture/create",
    response_model=Factory2LotMutationResponse,
)
def post_factory2_lot_create(
    payload: Factory2LotCreateRequest,
    session: Session = Depends(get_session),
) -> Factory2LotMutationResponse:
    lot_no, product_no, grade_no = create_factory2_lot(session, payload)
    return Factory2LotMutationResponse(
        ok=True,
        lot_no=lot_no,
        product_no=product_no,
        grade_no=grade_no,
    )


@router.post(
    "/factory2_lot_manufacture/update",
    response_model=Factory2LotMutationResponse,
)
def post_factory2_lot_update(
    payload: Factory2LotUpdateRequest,
    session: Session = Depends(get_session),
) -> Factory2LotMutationResponse:
    lot_no = update_factory2_lot(session, payload)
    return Factory2LotMutationResponse(ok=True, lot_no=lot_no, product_no=None)


@router.post(
    "/factory2_lot_manufacture/delete",
    response_model=Factory2LotMutationResponse,
)
def post_factory2_lot_delete(
    payload: Factory2LotDeleteRequest,
    session: Session = Depends(get_session),
) -> Factory2LotMutationResponse:
    lot_no = delete_factory2_lot(session, payload)
    return Factory2LotMutationResponse(ok=True, lot_no=lot_no, product_no=None)


@router.post(
    "/factory2_lot_manufacture/confirm_stock",
    response_model=Factory2LotConfirmStockResponse,
)
def post_factory2_lot_confirm_stock(
    payload: Factory2LotConfirmStockRequest,
    session: Session = Depends(get_session),
) -> Factory2LotConfirmStockResponse:
    lot_no, process_type = confirm_factory2_lot_stock(session, payload.lot_no)
    return Factory2LotConfirmStockResponse(
        ok=True,
        lot_no=lot_no,
        lot_status="3",
        process_type=process_type,
    )

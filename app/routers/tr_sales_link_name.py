"""tr_sales_link_name API（一覧・登録・更新・削除。販売商品名対照表登録 相当）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.deps import get_session
from app.entities.tr_sales_link_name.model import TrSalesLinkName
from app.entities.tr_sales_link_name.repository import TrSalesLinkNameRepository
from app.schemas.tr_sales_link_name import (
    TrSalesLinkNameCreatePayload,
    TrSalesLinkNameDeletePayload,
    TrSalesLinkNameMutationResponse,
    TrSalesLinkNameRead,
    TrSalesLinkNameUpdatePayload,
)

router = APIRouter(tags=["tr_sales_link_name"])


@router.get("/tr_sales_link_name", response_model=list[TrSalesLinkNameRead])
@router.get("/tr_sales_link_name/", response_model=list[TrSalesLinkNameRead])
def list_tr_sales_link_name(session: Session = Depends(get_session)) -> list[TrSalesLinkNameRead]:
    rows = TrSalesLinkNameRepository.list_all(session)
    return [TrSalesLinkNameRead.model_validate(r) for r in rows]


@router.post("/tr_sales_link_name/create", response_model=TrSalesLinkNameMutationResponse)
def create_tr_sales_link_name(
    payload: TrSalesLinkNameCreatePayload,
    session: Session = Depends(get_session),
) -> TrSalesLinkNameMutationResponse:
    sales_item_name = payload.sales_item_name.strip()
    if not sales_item_name:
        raise HTTPException(status_code=400, detail="販売表品名を入力してください")
    if TrSalesLinkNameRepository.get_by_pk(session, sales_item_name) is not None:
        raise HTTPException(status_code=409, detail="指定された販売表品名は既に登録済みです。")
    try:
        row = TrSalesLinkName(sales_item_name=sales_item_name, item_no=payload.item_no)
        TrSalesLinkNameRepository.create(session, row)
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="指定された販売表品名は既に登録済みです。") from exc
    return TrSalesLinkNameMutationResponse(ok=True)


@router.post("/tr_sales_link_name/update", response_model=TrSalesLinkNameMutationResponse)
def update_tr_sales_link_name(
    payload: TrSalesLinkNameUpdatePayload,
    session: Session = Depends(get_session),
) -> TrSalesLinkNameMutationResponse:
    sales_item_name = payload.sales_item_name.strip()
    if not sales_item_name:
        raise HTTPException(status_code=400, detail="販売表品名を入力してください")
    existing = TrSalesLinkNameRepository.get_by_pk(session, sales_item_name)
    if existing is None:
        raise HTTPException(status_code=404, detail="未登録の販売商品名対照表です")
    try:
        existing.item_no = payload.item_no
        TrSalesLinkNameRepository.update(session, existing)
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="販売商品名対照表の更新に失敗しました") from exc
    return TrSalesLinkNameMutationResponse(ok=True)


@router.post("/tr_sales_link_name/delete", response_model=TrSalesLinkNameMutationResponse)
def delete_tr_sales_link_name(
    payload: TrSalesLinkNameDeletePayload,
    session: Session = Depends(get_session),
) -> TrSalesLinkNameMutationResponse:
    sales_item_name = payload.sales_item_name.strip()
    deleted = TrSalesLinkNameRepository.delete_by_pk(session, sales_item_name)
    if not deleted:
        raise HTTPException(status_code=404, detail="未登録の販売商品名対照表です")
    return TrSalesLinkNameMutationResponse(ok=True)

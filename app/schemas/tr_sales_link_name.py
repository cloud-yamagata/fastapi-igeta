"""tr_sales_link_name API スキーマ（販売商品名対照表登録 相当）"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class TrSalesLinkNameRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    sales_item_name: str
    item_no: int


class TrSalesLinkNameCreatePayload(BaseModel):
    sales_item_name: str
    item_no: int


class TrSalesLinkNameUpdatePayload(BaseModel):
    sales_item_name: str
    item_no: int


class TrSalesLinkNameDeletePayload(BaseModel):
    sales_item_name: str


class TrSalesLinkNameMutationResponse(BaseModel):
    ok: bool = True

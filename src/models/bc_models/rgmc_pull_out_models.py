"""RGMC custom API v2.0 — Pull Out Header/Line Pydantic models (new TO/PO app tables)."""
from typing import Optional
from datetime import date
from pydantic import BaseModel


class RgmcPullOutHeaderCreate(BaseModel):
    customerStore: Optional[str] = None
    requestedDate: Optional[date] = None
    transferToCode: Optional[str] = None
    status: Optional[str] = None
    externalReference: Optional[str] = None


class RgmcPullOutHeaderUpdate(RgmcPullOutHeaderCreate):
    pass


class RgmcPullOutLineCreate(BaseModel):
    documentNo: Optional[str] = None
    binCode: Optional[str] = None
    binDescription: Optional[str] = None
    itemNo: Optional[str] = None
    itemDescription: Optional[str] = None
    quantity: Optional[float] = None
    unitPrice: Optional[float] = None
    amount: Optional[float] = None


class RgmcPullOutLineUpdate(RgmcPullOutLineCreate):
    pass

"""RGMC custom API v2.0 — Transfer Order receiving request models (Pag50327/50328/50908)."""
from typing import Optional
from pydantic import BaseModel


class TransferLineReceiveUpdate(BaseModel):
    qtyToReceive: float


class TransferReceiptRequestCreate(BaseModel):
    transferOrderNo: str
    discrepancyType: str
    comment: Optional[str] = None

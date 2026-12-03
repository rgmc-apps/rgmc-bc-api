"""Pydantic models for RGMC custom API v2.0 Item Reference endpoints (Pag50349)."""
from typing import Optional
from pydantic import BaseModel, ConfigDict


class RgmcItemReferenceV2Response(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: Optional[str] = None
    itemNo: Optional[str] = None
    referenceNo: Optional[str] = None
    referenceType: Optional[str] = None
    referenceTypeNo: Optional[str] = None
    unitOfMeasure: Optional[str] = None
    description: Optional[str] = None


class RgmcItemReferenceV2Create(BaseModel):
    itemNo: str
    referenceNo: str
    referenceType: str = "Customer"
    unitOfMeasure: Optional[str] = None
    description: Optional[str] = None

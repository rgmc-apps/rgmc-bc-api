"""RGMC custom API v2.0 — Pull Out Header/Line endpoints (new TO/PO app tables)."""
import logging
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Query, status
from src.services.bc_functions import (
    call_rgmc_v2_table,
    rgmc_v2_get_record,
    rgmc_v2_create_record,
    rgmc_v2_update_record,
    rgmc_v2_delete_record,
)
from src.models.bc_models.rgmc_pull_out_models import (
    RgmcPullOutHeaderCreate,
    RgmcPullOutHeaderUpdate,
    RgmcPullOutLineCreate,
    RgmcPullOutLineUpdate,
)
from src import config

logger = logging.getLogger("bc_routes.rgmc_pull_out")

rgmc_pull_out_header_router = APIRouter(prefix="/bc/custom/v2/pull-out-headers", tags=["BC RGMC Pull Out v2"])
rgmc_pull_out_line_router = APIRouter(prefix="/bc/custom/v2/pull-out-lines", tags=["BC RGMC Pull Out v2"])

_HEADER_TABLE = "pullOutHeaders"
_LINE_TABLE = "pullOutLines"


def _unwrap_list(bc_result: tuple) -> List[Dict[str, Any]]:
    http_status, data = bc_result
    if http_status != 200:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Business Central returned {http_status}: {data}",
        )
    return data.get("value", data)


def _unwrap_single(http_status: int, data: Any, label: str) -> Dict[str, Any]:
    if http_status == 404:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{label} not found")
    if http_status not in (200, 201):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Business Central returned {http_status}: {data}",
        )
    return data


# ---------------------------------------------------------------------------
# Pull Out Header
# ---------------------------------------------------------------------------

@rgmc_pull_out_header_router.get("", summary="List RGMC Pull Out Headers")
def list_pull_out_headers(
    company: Optional[str] = Query(None, description="BC company name (defaults to BC_COMPANY env var)"),
    filter: Optional[str] = Query(None, description="OData $filter expression"),
    select: Optional[str] = Query(None, description="OData $select"),
):
    try:
        result = call_rgmc_v2_table(_HEADER_TABLE, company_name=company or config.BC_COMPANY, odata_filter=filter, select=select)
        return {"data": _unwrap_list(result)}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error listing pull out headers: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@rgmc_pull_out_header_router.get("/{record_id}", summary="Get RGMC Pull Out Header by ID")
def get_pull_out_header(record_id: str, company: Optional[str] = Query(None, description="BC company name (defaults to BC_COMPANY env var)")):
    try:
        http_status, data = rgmc_v2_get_record(_HEADER_TABLE, record_id, company_name=company or config.BC_COMPANY)
        return _unwrap_single(http_status, data, "Pull Out Header")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching pull out header {record_id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@rgmc_pull_out_header_router.post("", summary="Create RGMC Pull Out Header", status_code=status.HTTP_201_CREATED)
def create_pull_out_header(
    body: RgmcPullOutHeaderCreate,
    company: Optional[str] = Query(None, description="BC company name (defaults to BC_COMPANY env var)"),
):
    try:
        payload = body.model_dump(exclude_none=True)
        http_status, data = rgmc_v2_create_record(_HEADER_TABLE, payload, company_name=company or config.BC_COMPANY)
        return _unwrap_single(http_status, data, "Pull Out Header")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creating pull out header: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@rgmc_pull_out_header_router.patch("/{record_id}", summary="Update RGMC Pull Out Header")
def update_pull_out_header(
    record_id: str,
    body: RgmcPullOutHeaderUpdate,
    company: Optional[str] = Query(None, description="BC company name (defaults to BC_COMPANY env var)"),
):
    try:
        payload = body.model_dump(exclude_none=True)
        if not payload:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No fields provided for update")
        http_status, data = rgmc_v2_update_record(_HEADER_TABLE, record_id, payload, company_name=company or config.BC_COMPANY)
        return _unwrap_single(http_status, data, "Pull Out Header")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating pull out header {record_id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@rgmc_pull_out_header_router.delete("/{record_id}", summary="Delete RGMC Pull Out Header", status_code=status.HTTP_204_NO_CONTENT)
def delete_pull_out_header(record_id: str, company: Optional[str] = Query(None, description="BC company name (defaults to BC_COMPANY env var)")):
    try:
        http_status = rgmc_v2_delete_record(_HEADER_TABLE, record_id, company_name=company or config.BC_COMPANY)
        if http_status == 404:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pull Out Header not found")
        if http_status not in (204, 200):
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Business Central returned {http_status}")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting pull out header {record_id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


# ---------------------------------------------------------------------------
# Pull Out Line
# ---------------------------------------------------------------------------

@rgmc_pull_out_line_router.get("", summary="List RGMC Pull Out Lines")
def list_pull_out_lines(
    company: Optional[str] = Query(None, description="BC company name (defaults to BC_COMPANY env var)"),
    filter: Optional[str] = Query(None, description="OData $filter expression"),
    select: Optional[str] = Query(None, description="OData $select"),
):
    try:
        result = call_rgmc_v2_table(_LINE_TABLE, company_name=company or config.BC_COMPANY, odata_filter=filter, select=select)
        return {"data": _unwrap_list(result)}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error listing pull out lines: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@rgmc_pull_out_line_router.get("/{record_id}", summary="Get RGMC Pull Out Line by ID")
def get_pull_out_line(record_id: str, company: Optional[str] = Query(None, description="BC company name (defaults to BC_COMPANY env var)")):
    try:
        http_status, data = rgmc_v2_get_record(_LINE_TABLE, record_id, company_name=company or config.BC_COMPANY)
        return _unwrap_single(http_status, data, "Pull Out Line")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching pull out line {record_id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@rgmc_pull_out_line_router.post("", summary="Create RGMC Pull Out Line", status_code=status.HTTP_201_CREATED)
def create_pull_out_line(
    body: RgmcPullOutLineCreate,
    company: Optional[str] = Query(None, description="BC company name (defaults to BC_COMPANY env var)"),
):
    try:
        payload = body.model_dump(exclude_none=True)
        http_status, data = rgmc_v2_create_record(_LINE_TABLE, payload, company_name=company or config.BC_COMPANY)
        return _unwrap_single(http_status, data, "Pull Out Line")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creating pull out line: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@rgmc_pull_out_line_router.patch("/{record_id}", summary="Update RGMC Pull Out Line")
def update_pull_out_line(
    record_id: str,
    body: RgmcPullOutLineUpdate,
    company: Optional[str] = Query(None, description="BC company name (defaults to BC_COMPANY env var)"),
):
    try:
        payload = body.model_dump(exclude_none=True)
        if not payload:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No fields provided for update")
        http_status, data = rgmc_v2_update_record(_LINE_TABLE, record_id, payload, company_name=company or config.BC_COMPANY)
        return _unwrap_single(http_status, data, "Pull Out Line")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating pull out line {record_id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@rgmc_pull_out_line_router.delete("/{record_id}", summary="Delete RGMC Pull Out Line", status_code=status.HTTP_204_NO_CONTENT)
def delete_pull_out_line(record_id: str, company: Optional[str] = Query(None, description="BC company name (defaults to BC_COMPANY env var)")):
    try:
        http_status = rgmc_v2_delete_record(_LINE_TABLE, record_id, company_name=company or config.BC_COMPANY)
        if http_status == 404:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pull Out Line not found")
        if http_status not in (204, 200):
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Business Central returned {http_status}")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting pull out line {record_id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))

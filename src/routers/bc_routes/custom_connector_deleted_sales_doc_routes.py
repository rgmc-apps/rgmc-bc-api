"""Custom Connector API — Deleted Sales Document Log read endpoints (Pag51040).

Same separate AL app as custom_connector_item_attributes_routes.py (github.com/Aaron-Alvarez-RGMC/
custom-connector-AL), own APIPublisher/APIGroup/object ID range - not part of the shared rgmc/
rgmccustom namespace.

Endpoints:
  GET /bc/custom-connector/deleted-sales-documents         — list
  GET /bc/custom-connector/deleted-sales-documents/{id}    — get single record by SystemId

Fields: id, entryNo, sourceTableNo, documentType, documentNo, lineNo, recordSystemId, deletedAt, companyName,
lastModifiedDateTime.
One row per Sales Header (sourceTableNo 36, lineNo 0) or Sales Line (37) deleted in BC, for every document type,
including the deletes done by posting and by Delete Invoiced Sales Orders. recordSystemId is the deleted record's
SystemId, i.e. the `id` the sales order / sales document routes returned for it. Rows are only ever inserted, so
lastModifiedDateTime (= insert time) works as an incremental cursor: it lets the sales order streams sync
incrementally and still drop orders BC has deleted.
"""
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, status

from src import config
from src.services.bc_functions import (
    call_custom_connector_table,
    custom_connector_get_record,
)

logger = logging.getLogger("bc_routes.custom_connector_deleted_sales_doc")

custom_connector_deleted_sales_doc_router = APIRouter(
    prefix="/bc/custom-connector/deleted-sales-documents",
    tags=["Custom Connector — Deleted Sales Documents"],
)

_TABLE = "deletedSalesDocuments"


def _unwrap_list(http_status: int, data: Any) -> List[Dict[str, Any]]:
    if http_status != 200:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Business Central returned {http_status}: {data}",
        )
    return data.get("value", data)


@custom_connector_deleted_sales_doc_router.get("", summary="List Deleted Sales Documents")
def list_deleted_sales_documents(
    filter: Optional[str] = Query(None, description="OData $filter expression (e.g. documentType eq 'Order')"),
    company: Optional[str] = Query(None, description="BC company name (defaults to BC_COMPANY env var)"),
    modified_from: Optional[str] = Query(
        None,
        description="Only records with lastModifiedDateTime on/after this ISO 8601 datetime (e.g. from Airbyte's incremental cursor). Combined with `filter` via AND if both are given.",
    ),
    limit: Optional[int] = Query(None, ge=1, le=5000, description="Max records to return in this page (BC $top). Omit for all matching records."),
    offset: Optional[int] = Query(None, ge=0, description="Records to skip before this page (BC $skip)."),
):
    """Return Deleted Sales Document Log records from BC (Pag51040)."""
    try:
        company_name = company or config.BC_COMPANY
        odata_filter = filter
        if modified_from:
            clause = f"lastModifiedDateTime ge {modified_from}"
            odata_filter = f"({odata_filter}) and {clause}" if odata_filter else clause
        http_status, data = call_custom_connector_table(
            _TABLE, company_name=company_name, odata_filter=odata_filter, top=limit, skip=offset
        )
        return {"data": _unwrap_list(http_status, data)}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error listing deleted sales documents: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@custom_connector_deleted_sales_doc_router.get("/{record_id}", summary="Get Deleted Sales Document by ID")
def get_deleted_sales_document(
    record_id: str,
    company: Optional[str] = Query(None, description="BC company name (defaults to BC_COMPANY env var)"),
):
    """Fetch a single Deleted Sales Document Log record by SystemId from BC."""
    try:
        http_status, data = custom_connector_get_record(
            table_endpoint=_TABLE,
            record_id=record_id,
            company_name=company or config.BC_COMPANY,
        )
        if http_status == 404:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Deleted Sales Document record '{record_id}' not found",
            )
        if http_status != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Business Central returned {http_status}: {data}",
            )
        return data
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching deleted sales document {record_id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))

"""Custom Connector API — Sales Header Archive read endpoints (Pag51037).

Same separate AL app as custom_connector_item_attributes_routes.py (github.com/Aaron-Alvarez-RGMC/
custom-connector-AL), own APIPublisher/APIGroup/object ID range - not part of the shared rgmc/
rgmccustom namespace.

Endpoints:
  GET /bc/custom-connector/sales-header-archives         — list
  GET /bc/custom-connector/sales-header-archives/{id}    — get single record by SystemId

Fields: id, documentType, no, docNoOccurrence, versionNo, sellToCustomerNo, sellToCustomerName, sellToContactNo,
postingDate, documentDate, orderDate, status, salespersonCode, currencyCode, externalDocumentNo, locationCode,
shortcutDimension1Code, shortcutDimension2Code, archivedBy, dateArchived, timeArchived, shipToCode, shipToName,
requestedDeliveryDate, pricesIncludingVat, paymentTermsCode, companyName, lastModifiedDateTime.
Same records and ids (SystemId of the archive record) as the RGMC_ERAR archive page behind
/bc/custom/v2/sales-header-archives (Pag50333), plus the ship-to, requested delivery date, prices including VAT
and payment terms, which that page does not publish. The old route stays for other callers.
"""
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, status

from src import config
from src.services.bc_functions import (
    call_custom_connector_table,
    custom_connector_get_record,
)

logger = logging.getLogger("bc_routes.custom_connector_sales_header_archive")

custom_connector_sales_header_archive_router = APIRouter(
    prefix="/bc/custom-connector/sales-header-archives",
    tags=["Custom Connector — Sales Header Archive"],
)

_TABLE = "salesHeaderArchives"


def _unwrap_list(http_status: int, data: Any) -> List[Dict[str, Any]]:
    if http_status != 200:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Business Central returned {http_status}: {data}",
        )
    return data.get("value", data)


@custom_connector_sales_header_archive_router.get("", summary="List Sales Header Archives")
def list_sales_header_archives(
    filter: Optional[str] = Query(None, description="OData $filter expression (e.g. documentType eq 'Order')"),
    company: Optional[str] = Query(None, description="BC company name (defaults to BC_COMPANY env var)"),
    modified_from: Optional[str] = Query(
        None,
        description="Only records with lastModifiedDateTime on/after this ISO 8601 datetime (e.g. from Airbyte's incremental cursor). Combined with `filter` via AND if both are given.",
    ),
    limit: Optional[int] = Query(None, ge=1, le=5000, description="Max records to return in this page (BC $top). Omit for all matching records."),
    offset: Optional[int] = Query(None, ge=0, description="Records to skip before this page (BC $skip)."),
):
    """Return Sales Header Archive records from BC (Pag51037)."""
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
        logger.error(f"Error listing sales header archives: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@custom_connector_sales_header_archive_router.get("/{record_id}", summary="Get Sales Header Archive by ID")
def get_sales_header_archive(
    record_id: str,
    company: Optional[str] = Query(None, description="BC company name (defaults to BC_COMPANY env var)"),
):
    """Fetch a single Sales Header Archive record by SystemId from BC."""
    try:
        http_status, data = custom_connector_get_record(
            table_endpoint=_TABLE,
            record_id=record_id,
            company_name=company or config.BC_COMPANY,
        )
        if http_status == 404:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Sales Header Archive record '{record_id}' not found",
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
        logger.error(f"Error fetching sales header archive {record_id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))

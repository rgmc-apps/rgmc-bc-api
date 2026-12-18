"""Manual SO-import buffer reconciliation.

Reads the Firestore buffer rgmc-worker-pool owns (so_buffer_{env}) and lets a human save
a resolved BC link for a raw SKU code / customer branch name / customer name shared by
one or more buffered orders — for the sbic-manual-trigger-page reconciliation UI.

Saved overrides ARE consumed by rgmc-worker-pool's reprocess logic: apply_resolution_to_buffer
(below) patches the resolved link directly onto the affected buffer doc(s)
(header.resolvedShipTo/resolvedCustomer, line.resolvedItem), and so_import_worker.py's
_create_order/_resolve_valid_lines read those fields first, ahead of their own automatic
ship-to/item matching. Reprocessing itself still goes through rgmc-gcp-api's existing
POST /customerpoul/reprocess-buffer, unchanged by this feature.
"""
import logging
from typing import List, Optional

from fastapi import APIRouter, Body, HTTPException, Query, status

from src.services.so_buffer_service import (
    VALID_OVERRIDE_TYPES,
    add_missing_lines_to_buffer,
    apply_customer_shipto_fixes,
    apply_missing_item_fixes,
    apply_resolution_to_buffer,
    create_buffer_entry,
    delete_customer_shipto_fix,
    delete_missing_item_fix,
    delete_override,
    delete_shipto_fix,
    get_reprocess_run,
    list_bridge_run_history,
    list_bridge_run_locks,
    list_buffer_history,
    list_buffered_orders,
    list_handoff_history,
    record_manual_handoff,
    list_customer_shipto_fix_history,
    list_customer_shipto_fixes,
    list_inactive_pos,
    list_inactive_skus,
    list_missing_item_fix_history,
    list_missing_item_fixes,
    list_overrides,
    list_reference,
    list_shipto_fix_history,
    list_shipto_fixes,
    mark_po_inactive,
    mark_sku_inactive,
    queue_customer_shipto_fix,
    queue_missing_item_fix,
    queue_shipto_fix,
    record_history_entry,
    save_override,
    unmark_po_inactive,
    unmark_sku_inactive,
)

logger = logging.getLogger("bc_routes.so_buffer")

so_buffer_router = APIRouter(
    prefix="/bc/custom/v2/so-buffer",
    tags=["BC Custom Extended — SO Buffer Reconciliation"],
)


@so_buffer_router.get("", summary="List buffered/failed POUL SO-import orders")
def get_buffered_orders(
    company: Optional[str] = Query(None, description="BC company code (e.g. SBIC, MTC). Omit for all companies."),
):
    """Read-only mirror of rgmc-worker-pool's Firestore so_buffer_{env} collection."""
    try:
        orders = list_buffered_orders(company=company)
        return {"data": orders, "total": len(orders)}
    except Exception as e:
        logger.error(f"Error listing buffered orders: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.post(
    "/manual-entry",
    summary="Manually create a new SO-import buffer entry (e.g. from a BigQuery lookup)",
    status_code=status.HTTP_201_CREATED,
)
def post_manual_buffer_entry(
    header: dict = Body(..., embed=True, description="Buffer doc header — poRefNumber, customerName, customerBranchName, poDate, etc."),
    lines: List[dict] = Body([], embed=True, description="Buffer doc lines — customerSKUCode, poQty, etc."),
    company: str = Body(..., embed=True, description="BC company code this order belongs to (e.g. SBIC, MTC)"),
    src_company: str = Body("", embed=True, description="Descriptive source label, e.g. 'manual-bq-lookup:SBIC'"),
    created_by: str = Body("", embed=True, description="Who added this (free text, shown in the buffer doc's last_error)"),
):
    if not header.get("poRefNumber"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="header.poRefNumber is required")
    if not company:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="company is required")
    try:
        return create_buffer_entry(header, lines, company, src_company, created_by)
    except Exception as e:
        logger.error(f"Error creating manual buffer entry: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.post(
    "/merge-lines",
    summary="Add missing detail lines to an order ALREADY sitting in the buffer (e.g. a BigQuery lookup found extra lines)",
)
def post_merge_buffer_lines(
    po_ref_number: str = Body(..., embed=True, description="The already-buffered order's poRefNumber"),
    lines: List[dict] = Body(..., embed=True, description="Candidate lines — only ones not already present (matched by customerSKUCode, falling back to customerSKUDesc) are appended"),
):
    if not po_ref_number:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="po_ref_number is required")
    try:
        result = add_missing_lines_to_buffer(po_ref_number, lines)
    except Exception as e:
        logger.error(f"Error merging lines into buffer entry {po_ref_number}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existing buffer entry for PO ref {po_ref_number!r} — create one instead",
        )
    return result


@so_buffer_router.get("/overrides", summary="List saved manual reconciliation links")
def get_overrides(
    type: Optional[str] = Query(None, description="Filter by override type: sku, branch, customer, or uom."),
):
    if type and type not in VALID_OVERRIDE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"type must be one of {VALID_OVERRIDE_TYPES}",
        )
    try:
        overrides = list_overrides(override_type=type)
        return {"data": overrides, "total": len(overrides)}
    except Exception as e:
        logger.error(f"Error listing overrides: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.post("/overrides", summary="Save a manual reconciliation link", status_code=status.HTTP_201_CREATED)
def post_override(
    type: str = Body(..., embed=True, description="sku | branch | customer | uom"),
    key: str = Body(..., embed=True, description="Raw SKU code / branch name / customer name being resolved, or \"{itemNo}::{rawUom}\" for uom"),
    resolved: dict = Body(..., embed=True, description="The chosen BC record's fields"),
    resolved_by: str = Body("", embed=True, description="Who resolved this link (free text)"),
    buffer_ids: List[str] = Body(
        [],
        embed=True,
        description="Buffered order doc IDs this resolution applies to — also patched "
                    "directly onto each doc's header/lines, not just the overrides collection.",
    ),
):
    if type not in VALID_OVERRIDE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"type must be one of {VALID_OVERRIDE_TYPES}",
        )
    if not key.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="key must not be blank")
    if not resolved:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="resolved must not be empty")
    try:
        result = save_override(type, key, resolved, resolved_by, buffer_ids=buffer_ids)
        if buffer_ids:
            patched = apply_resolution_to_buffer(type, key, resolved, buffer_ids)
            result["buffer_docs_patched"] = patched
        return result
    except Exception as e:
        logger.error(f"Error saving override: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.get(
    "/reference",
    summary="List the full resolution history (append-only, every save ever made)",
)
def get_reference(
    type: Optional[str] = Query(None, description="Filter by override type: sku, branch, customer, or uom."),
    key: Optional[str] = Query(None, description="Filter to one exact raw key (SKU code / branch name / customer name / \"{itemNo}::{rawUom}\")."),
):
    if type and type not in VALID_OVERRIDE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"type must be one of {VALID_OVERRIDE_TYPES}",
        )
    try:
        history = list_reference(override_type=type, key=key)
        return {"data": history, "total": len(history)}
    except Exception as e:
        logger.error(f"Error listing reference history: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.delete(
    "/overrides/{override_id}",
    summary="Remove a saved manual link",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_override_route(override_id: str):
    try:
        delete_override(override_id)
    except Exception as e:
        logger.error(f"Error deleting override {override_id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.get(
    "/reprocess-status/{run_id}",
    summary="Status of one manual reprocess-buffer run (ongoing / done / error)",
)
def get_reprocess_status(run_id: str):
    """Read rgmc-worker-pool's Firestore reprocess_runs_{env}/{run_id}, written as it
    processes the Pub/Sub message rgmc-gcp-api's POST /customerpoul/reprocess-buffer
    published (that response includes this same run_id)."""
    try:
        return get_reprocess_run(run_id)
    except Exception as e:
        logger.error(f"Error reading reprocess run {run_id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.get(
    "/bridge-run-locks",
    summary="Status of every BigQuery-bridge automated-trigger lock (running/idle/stale)",
)
def get_bridge_run_locks():
    """Read rgmc-worker-pool's Firestore bridge_run_lock_{env} — one doc per
    group_code (customerpoul/customerra/onlinesalespo), written by its
    bridge_run_lock.try_start/finish as it gates automated (Eventarc-triggered) bridge
    runs. For the Monitoring page's trigger-status modal."""
    try:
        return {"locks": list_bridge_run_locks()}
    except Exception as e:
        logger.error(f"Error reading bridge run locks: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.get(
    "/bridge-run-history",
    summary="Past BigQuery-bridge runs (automated or manual), most recent first",
)
def get_bridge_run_history(
    group_code: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
):
    """Read rgmc-worker-pool's Firestore bridge_run_history_{env} — an append-only log
    of every bridge run, written by bigquery_bridge_worker.py as each one finishes.
    For the Monitoring page's trigger-status modal's "previous triggers" list."""
    try:
        return {"runs": list_bridge_run_history(
            group_code=group_code, date_from=date_from, date_to=date_to, limit=limit,
        )}
    except Exception as e:
        logger.error(f"Error reading bridge run history: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.get(
    "/inactive-skus",
    summary="List SKU codes marked inactive (excluded from the Items (SKU) tab/counts)",
)
def get_inactive_skus():
    try:
        rows = list_inactive_skus()
        return {"data": rows, "total": len(rows)}
    except Exception as e:
        logger.error(f"Error listing inactive SKUs: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.post(
    "/inactive-skus",
    summary="Mark a SKU code (or description) inactive",
    status_code=status.HTTP_201_CREATED,
)
def post_inactive_sku(
    key: str = Body(..., embed=True, description="Raw SKU code (or description, for a blank-SKU group) to exclude"),
    marked_by: str = Body("", embed=True, description="Who marked this inactive (free text)"),
    reason: str = Body("", embed=True, description="Optional reason code, e.g. 'document_ai_mistake' for a line Document AI mis-extracted from a branch/warehouse label rather than a real product"),
):
    if not key.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="key must not be blank")
    try:
        return mark_sku_inactive(key, marked_by, reason or None)
    except Exception as e:
        logger.error(f"Error marking SKU inactive: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.delete(
    "/inactive-skus/{doc_id}",
    summary="Reactivate a SKU (undo mark-inactive)",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_inactive_sku(doc_id: str):
    try:
        unmark_sku_inactive(doc_id)
    except Exception as e:
        logger.error(f"Error reactivating SKU {doc_id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.get(
    "/inactive-pos",
    summary="List PO refs marked inactive (whole-order exclusion, coarser than inactive-skus)",
)
def get_inactive_pos():
    try:
        rows = list_inactive_pos()
        return {"data": rows, "total": len(rows)}
    except Exception as e:
        logger.error(f"Error listing inactive POs: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.post(
    "/inactive-pos",
    summary="Mark a whole buffered PO ref inactive — excluded entirely from every reconcile tab and every future reprocess pass",
    status_code=status.HTTP_201_CREATED,
)
def post_inactive_po(
    po_ref: str = Body(..., embed=True, description="poRefNumber of the buffered order to exclude"),
    marked_by: str = Body("", embed=True, description="Who marked this inactive (free text)"),
):
    if not po_ref.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="po_ref must not be blank")
    try:
        return mark_po_inactive(po_ref, marked_by)
    except Exception as e:
        logger.error(f"Error marking PO inactive: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.delete(
    "/inactive-pos/{doc_id}",
    summary="Reactivate a PO (undo mark-inactive)",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_inactive_po(doc_id: str):
    try:
        unmark_po_inactive(doc_id)
    except Exception as e:
        logger.error(f"Error reactivating PO {doc_id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.get(
    "/history",
    summary="List buffer-reconciliation history (every PO a reprocess-buffer run touched)",
)
def get_buffer_history(
    company: Optional[str] = Query(None, description="BC company code (e.g. SBIC, MTC)."),
    po_ref: Optional[str] = Query(None, description="Filter to one exact poRefNumber."),
    outcome: Optional[str] = Query(None, description="Filter by outcome: resolved, still_buffered, or failed."),
    run_id: Optional[str] = Query(None, description="Filter to one reprocess-buffer run."),
):
    """Read-only mirror of rgmc-worker-pool's Firestore so_buffer_history_{env}
    collection — one record per PO per manual reprocess-buffer attempt, including the
    header/lines snapshot at that attempt, the outcome, and who triggered it."""
    try:
        history = list_buffer_history(company=company, po_ref=po_ref, outcome=outcome, run_id=run_id)
        return {"data": history, "total": len(history)}
    except Exception as e:
        logger.error(f"Error listing buffer history: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.get(
    "/handoff-history",
    summary="List BigQuery-bridge handoff history (one record per PO ref, with MSSQL + BC status)",
)
def get_handoff_history(
    group_code: Optional[str] = Query(None, description="Filter by group_code: customerpoul, customerra, or onlinesalespo."),
    mssql_status: Optional[str] = Query(None, description="Filter by MSSQL insert status: inserted or error."),
    bc_status: Optional[str] = Query(None, description="Filter by BC status: pending, created, buffered, error, or not_attempted."),
    date: Optional[str] = Query(None, description="Filter to one exact date, YYYY-MM-DD."),
    date_from: Optional[str] = Query(None, description="Filter to this date (YYYY-MM-DD) or later, inclusive."),
    date_to: Optional[str] = Query(None, description="Filter to this date (YYYY-MM-DD) or earlier, inclusive."),
):
    """Read-only mirror of rgmc-worker-pool's Firestore bridge_handoff_history_{env}
    collection — one record per PO ref handed off by the BigQuery bridge (or manually
    retriggered from the Upload Dashboard), with its own MSSQL insert status and BC
    Sales Order status side by side. Deliberately not the full header/detail rows —
    those already live in BigQuery/MSSQL."""
    try:
        history = list_handoff_history(
            group_code=group_code, mssql_status=mssql_status, bc_status=bc_status,
            date=date, date_from=date_from, date_to=date_to,
        )
        return {"data": history, "total": len(history)}
    except Exception as e:
        logger.error(f"Error listing handoff history: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.post(
    "/handoff-history/manual-entry",
    summary="Manually record a handoff-history entry for one PO (the Upload Dashboard's Retrigger Handoff button)",
    status_code=status.HTTP_201_CREATED,
)
def post_manual_handoff_entry(
    po_ref_number: str = Body(..., embed=True, description="The PO ref that was just re-sent to MSSQL"),
    file_name: Optional[str] = Body(None, embed=True, description="BigQuery fileName this PO came from, if known"),
    mssql_status: str = Body(..., embed=True, description="inserted | error — the outcome of the insert-from-bigquery call"),
    error: Optional[str] = Body(None, embed=True, description="Error detail, if mssql_status is 'error'"),
    trigger_status: Optional[str] = Body(None, embed=True, description="promoted | not_promoted | unknown — CustomerPOULBQ's AFTER INSERT trigger's actual result, if checked"),
):
    if mssql_status not in ("inserted", "error"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="mssql_status must be one of: inserted, error")
    try:
        return record_manual_handoff(po_ref_number, file_name, mssql_status, error=error, trigger_status=trigger_status)
    except Exception as e:
        logger.error(f"Error recording manual handoff entry: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.post(
    "/history/manual-entry",
    summary="Manually record a buffer-history entry (e.g. a BigQuery-lookup insert blocked by an existing BC order)",
    status_code=status.HTTP_201_CREATED,
)
def post_manual_history_entry(
    header: dict = Body(..., embed=True, description="Header snapshot at the time of this attempt — poRefNumber, customerName, etc."),
    lines: List[dict] = Body([], embed=True, description="Line snapshot at the time of this attempt"),
    company: str = Body(..., embed=True, description="BC company code (e.g. SBIC, MTC)"),
    outcome: str = Body(..., embed=True, description="resolved | still_buffered | failed"),
    triggered_by: Optional[dict] = Body(None, embed=True, description="{name, company, department, email} of who triggered this"),
    so_number: Optional[str] = Body(None, embed=True, description="The existing BC Sales Order's Document No., if known"),
    detail: Optional[str] = Body(None, embed=True, description="Free-text note, e.g. why this was blocked"),
):
    if not header.get("poRefNumber"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="header.poRefNumber is required")
    if outcome not in ("resolved", "still_buffered", "failed"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="outcome must be one of: resolved, still_buffered, failed")
    try:
        return record_history_entry(header, lines, company, outcome, triggered_by, so_number=so_number, detail=detail)
    except Exception as e:
        logger.error(f"Error recording manual history entry: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.get(
    "/shipto-fixes",
    summary="List queued/attempted Ship-to Code fixes for already-created BC Sales Orders",
)
def get_shipto_fixes(
    company: Optional[str] = Query(None, description="BC company code (e.g. SBIC)."),
    applied: Optional[bool] = Query(None, description="Filter to only-pending (false) or only-applied (true). Omit for both."),
):
    try:
        fixes = list_shipto_fixes(company=company, applied=applied)
        return {"data": fixes, "total": len(fixes)}
    except Exception as e:
        logger.error(f"Error listing ship-to fixes: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.post(
    "/shipto-fixes",
    summary="Queue a Ship-to Code fix for an already-created BC Sales Order (applied later, in batch)",
    status_code=status.HTTP_201_CREATED,
)
def post_shipto_fix(
    company: str = Body(..., embed=True, description="BC company code (e.g. SBIC)"),
    order_id: str = Body(..., embed=True, description="The Sales Order's BC SystemId"),
    order_no: str = Body("", embed=True, description="The Sales Order's Document No., for display"),
    po_ref: str = Body("", embed=True, description="The order's External Document No. (PO ref) — used to re-find it fresh at Apply time"),
    ship_to_code: str = Body(..., embed=True, description="The BC Ship-to Address code to apply"),
    ship_to_name: str = Body("", embed=True, description="The ship-to's name, for display"),
    ship_to_customer_no: str = Body("", embed=True, description="The ship-to address's own customerNumber in BC — re-checked against the order's sellToCustomerNo right before patching (BC's Ship-to Address table is scoped per customer)"),
    resolved_by: str = Body("", embed=True, description="Who picked this link (free text)"),
    source: str = Body("", embed=True, description="How this candidate was found, e.g. 'saved branch override' or 'fuzzy match'"),
):
    if not company:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="company is required")
    if not order_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="order_id is required")
    if not ship_to_code:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="ship_to_code is required")
    try:
        return queue_shipto_fix(company, order_id, order_no, po_ref, ship_to_code, ship_to_name, resolved_by, source, ship_to_customer_no=ship_to_customer_no)
    except Exception as e:
        logger.error(f"Error queuing ship-to fix: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.delete(
    "/shipto-fixes/{fix_id}",
    summary="Cancel a queued Ship-to Code fix before it's applied",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_shipto_fix_route(fix_id: str):
    try:
        if not delete_shipto_fix(fix_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No queued fix {fix_id!r}")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error cancelling ship-to fix {fix_id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.get(
    "/shipto-fix-history",
    summary="Search Ship-to Code fix attempt history (applied/skipped/failed) by PO ref or order number",
)
def get_shipto_fix_history(
    po_ref: Optional[str] = Query(None, description="Filter to one exact External Document No. (PO ref)."),
    order_no: Optional[str] = Query(None, description="Filter to one exact BC Sales Order Document No."),
    company: Optional[str] = Query(None, description="BC company code (e.g. SBIC)."),
    outcome: Optional[str] = Query(None, description="Filter by outcome: applied, already_resolved, skipped, or failed."),
):
    """Read-only mirror of rgmc-worker-pool's Firestore so_shipto_fix_history_{env}
    collection — one record per fix per Apply Ship-To Fixes attempt, so a human can
    look up exactly what ship-to was applied to a PO/order, when, and by whom, to find
    and correct a wrong link after the fact."""
    try:
        history = list_shipto_fix_history(po_ref=po_ref, order_no=order_no, company=company, outcome=outcome)
        return {"data": history, "total": len(history)}
    except Exception as e:
        logger.error(f"Error listing ship-to fix history: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.get(
    "/missing-item-fixes",
    summary="List queued/attempted missing-item fixes for already-created BC Sales Orders",
)
def get_missing_item_fixes(
    company: Optional[str] = Query(None, description="BC company code (e.g. SBIC)."),
    applied: Optional[bool] = Query(None, description="Filter to only-pending (false) or only-applied (true). Omit for both."),
):
    try:
        fixes = list_missing_item_fixes(company=company, applied=applied)
        return {"data": fixes, "total": len(fixes)}
    except Exception as e:
        logger.error(f"Error listing missing-item fixes: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.post(
    "/missing-item-fixes",
    summary="Queue a missing-item fix for an already-created BC Sales Order (applied later, in batch)",
    status_code=status.HTTP_201_CREATED,
)
def post_missing_item_fix(
    company: str = Body(..., embed=True, description="BC company code (e.g. SBIC)"),
    order_id: str = Body(..., embed=True, description="The Sales Order's BC SystemId"),
    order_no: str = Body("", embed=True, description="The Sales Order's Document No., for display"),
    po_ref: str = Body("", embed=True, description="The order's External Document No. (PO ref), for display"),
    sku_key: str = Body(..., embed=True, description="The grouping key for this line (customer_sku_code, or a derived key for blank-SKU lines)"),
    customer_sku_code: str = Body("", embed=True, description="The raw customer SKU code from Document AI"),
    customer_sku_desc: str = Body("", embed=True, description="The raw customer SKU description from Document AI"),
    item_no: str = Body(..., embed=True, description="The resolved BC Item No. to insert"),
    item_description: str = Body("", embed=True, description="The resolved BC item's description"),
    po_qty: float = Body(..., embed=True, description="Quantity to insert, from Document AI"),
    unit_of_measurement: str = Body("", embed=True, description="Unit of measure code"),
    unit_price: float = Body(0, embed=True, description="Unit price, from Document AI"),
    resolved_by: str = Body("", embed=True, description="Who linked/queued this (free text)"),
):
    if not company:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="company is required")
    if not order_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="order_id is required")
    if not item_no:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="item_no is required")
    try:
        return queue_missing_item_fix(
            company, order_id, order_no, po_ref, sku_key, customer_sku_code, customer_sku_desc,
            item_no, item_description, po_qty, unit_of_measurement, unit_price, resolved_by,
        )
    except Exception as e:
        logger.error(f"Error queuing missing-item fix: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.delete(
    "/missing-item-fixes/{fix_id}",
    summary="Cancel a queued missing-item fix before it's applied",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_missing_item_fix_route(fix_id: str):
    try:
        if not delete_missing_item_fix(fix_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No queued fix {fix_id!r}")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error cancelling missing-item fix {fix_id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.get(
    "/missing-item-fix-history",
    summary="Search missing-item fix attempt history (applied/already_present/failed) by PO ref or order number",
)
def get_missing_item_fix_history(
    po_ref: Optional[str] = Query(None, description="Filter to one exact External Document No. (PO ref)."),
    order_no: Optional[str] = Query(None, description="Filter to one exact BC Sales Order Document No."),
    company: Optional[str] = Query(None, description="BC company code (e.g. SBIC)."),
    outcome: Optional[str] = Query(None, description="Filter by outcome: applied, already_present, or failed."),
):
    try:
        history = list_missing_item_fix_history(po_ref=po_ref, order_no=order_no, company=company, outcome=outcome)
        return {"data": history, "total": len(history)}
    except Exception as e:
        logger.error(f"Error listing missing-item fix history: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.post(
    "/missing-item-fixes/apply",
    summary="Apply every pending queued missing-item fix for a company (optionally scoped to specific orders), synchronously",
)
def post_apply_missing_item_fixes(
    company: str = Body(..., embed=True, description="BC company code (e.g. SBIC)"),
    order_ids: Optional[List[str]] = Body(None, embed=True, description="Limit to these BC Sales Order SystemIds; omit to apply every pending fix for the company"),
    applied_by: str = Body("", embed=True, description="Who triggered this Apply run (free text)"),
):
    if not company:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="company is required")
    try:
        return apply_missing_item_fixes(company, order_ids=order_ids, applied_by=applied_by)
    except Exception as e:
        logger.error(f"Error applying missing-item fixes: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.get(
    "/customer-shipto-fixes",
    summary="List queued/attempted customer+ship-to fixes for already-created BC Sales Orders",
)
def get_customer_shipto_fixes(
    company: Optional[str] = Query(None, description="BC company code (e.g. SBIC)."),
    applied: Optional[bool] = Query(None, description="Filter to only-pending (false) or only-applied (true). Omit for both."),
):
    try:
        fixes = list_customer_shipto_fixes(company=company, applied=applied)
        return {"data": fixes, "total": len(fixes)}
    except Exception as e:
        logger.error(f"Error listing customer/ship-to fixes: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.post(
    "/customer-shipto-fixes",
    summary="Queue a Sell-to Customer No. + Ship-to Code correction for an already-created BC Sales Order (applied later, in batch)",
    status_code=status.HTTP_201_CREATED,
)
def post_customer_shipto_fix(
    company: str = Body(..., embed=True, description="BC company code (e.g. SBIC)"),
    order_id: str = Body(..., embed=True, description="The Sales Order's BC SystemId"),
    order_no: str = Body("", embed=True, description="The Sales Order's Document No., for display"),
    po_ref: str = Body("", embed=True, description="The order's External Document No. (PO ref), for display"),
    current_customer_no: str = Body("", embed=True, description="The order's Sell-to Customer No. at queue time, for display"),
    current_customer_name: str = Body("", embed=True, description="The order's Sell-to Customer Name at queue time, for display"),
    current_ship_to_code: str = Body("", embed=True, description="The order's Ship-to Code at queue time, for display"),
    new_customer_no: str = Body(..., embed=True, description="The chosen ship-to address's own BC Customer No. to set as Sell-to Customer No."),
    new_customer_name: str = Body("", embed=True, description="The chosen ship-to address's owning customer's name, for display"),
    new_ship_to_code: str = Body(..., embed=True, description="The chosen BC Ship-to Code to set"),
    new_ship_to_name: str = Body("", embed=True, description="The chosen ship-to address's name, for display"),
    resolved_by: str = Body("", embed=True, description="Who linked/queued this (free text)"),
    source: str = Body("", embed=True, description="Where the candidate came from (e.g. a BC ship-to search), for display"),
):
    if not company:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="company is required")
    if not order_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="order_id is required")
    if not new_ship_to_code:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="new_ship_to_code is required")
    if not new_customer_no:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="new_customer_no is required")
    try:
        return queue_customer_shipto_fix(
            company, order_id, order_no, po_ref,
            current_customer_no, current_customer_name, current_ship_to_code,
            new_customer_no, new_customer_name, new_ship_to_code, new_ship_to_name,
            resolved_by, source,
        )
    except Exception as e:
        logger.error(f"Error queuing customer/ship-to fix: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.delete(
    "/customer-shipto-fixes/{fix_id}",
    summary="Cancel a queued customer/ship-to fix before it's applied",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_customer_shipto_fix_route(fix_id: str):
    try:
        if not delete_customer_shipto_fix(fix_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No queued fix {fix_id!r}")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error cancelling customer/ship-to fix {fix_id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.get(
    "/customer-shipto-fix-history",
    summary="Search customer/ship-to fix attempt history (applied/already_present/failed) by PO ref or order number",
)
def get_customer_shipto_fix_history(
    po_ref: Optional[str] = Query(None, description="Filter to one exact External Document No. (PO ref)."),
    order_no: Optional[str] = Query(None, description="Filter to one exact BC Sales Order Document No."),
    company: Optional[str] = Query(None, description="BC company code (e.g. SBIC)."),
    outcome: Optional[str] = Query(None, description="Filter by outcome: applied, already_present, or failed."),
):
    try:
        history = list_customer_shipto_fix_history(po_ref=po_ref, order_no=order_no, company=company, outcome=outcome)
        return {"data": history, "total": len(history)}
    except Exception as e:
        logger.error(f"Error listing customer/ship-to fix history: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@so_buffer_router.post(
    "/customer-shipto-fixes/apply",
    summary="Apply every pending queued customer/ship-to fix for a company (optionally scoped to specific orders), synchronously",
)
def post_apply_customer_shipto_fixes(
    company: str = Body(..., embed=True, description="BC company code (e.g. SBIC)"),
    order_ids: Optional[List[str]] = Body(None, embed=True, description="Limit to these BC Sales Order SystemIds; omit to apply every pending fix for the company"),
    applied_by: str = Body("", embed=True, description="Who triggered this Apply run (free text)"),
):
    if not company:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="company is required")
    try:
        return apply_customer_shipto_fixes(company, order_ids=order_ids, applied_by=applied_by)
    except Exception as e:
        logger.error(f"Error applying customer/ship-to fixes: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))

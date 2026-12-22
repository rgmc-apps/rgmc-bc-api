import threading
import src.config as config
from src.services.bc_functions import ServiceWarmingError
from contextlib import asynccontextmanager
import copy
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, ORJSONResponse
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from src.logger import logger
from src.routers import (
    healthrouter,
    bc_router,
    sales_order_router,
    item_router,
    customer_router,
    sales_credit_memo_router,
    retail_customer_router,
    sales_return_order_router,
    rgmc_contact_router,
    item_category_router,
    rgmc_item_router,
    rgmc_item_family_router,
    rgmc_item_price_router,
    rgmc_item_price_v2_router,
    rgmc_item_price_v3_router,
    rgmc_sales_order_router,
    rgmc_company_v2_router,
    rgmc_customer_v2_router,
    rgmc_retail_customer_v2_router,
    rgmc_contact_v2_router,
    rgmc_item_v2_router,
    rgmc_item_family_v2_router,
    rgmc_sales_return_order_v2_router,
    rgmc_sales_order_v2_router,
    rgmc_warehouse_activity_v2_router,
    rgmc_pull_out_header_router,
    rgmc_pull_out_line_router,
    task_router,
    item_price_firestore_router,
    rgmc_price_list_header_router,
    deferred_router,
    test_router,
    bc_custom_extended_router,
    session_history_router,
    so_buffer_router,
    bq_lookup_report_router,
    rgmc_ship_to_v2_router,
    rgmc_item_reference_v2_router,
    rgmc_ai_lookup_name_v2_router,
    rgmc_ai_lookup_branch_name_v2_router,
    custom_connector_item_attributes_router,
    custom_connector_return_receipt_line_router,
    custom_connector_transaction_header_router,
    custom_connector_transaction_sales_entry_router,
    custom_connector_trans_payment_entry_router,
    custom_connector_bin_router,
    custom_connector_warehouse_entry_router,
    custom_connector_customer_location_router,
    custom_connector_retail_product_group_extended_router,
    custom_connector_sales_shipment_header_router,
    custom_connector_sales_header_archive_router,
    custom_connector_deleted_sales_doc_router,
    custom_connector_sales_invoice_header_router,
    custom_connector_sales_invoice_line_router,
    custom_connector_sales_order_header_router,
    custom_connector_sales_order_line_router,
    custom_connector_ship_to_address_router,
    custom_connector_item_unit_of_measure_router,
    custom_connector_item_reference_router,
    custom_connector_customer_classification_router,
    custom_connector_salesperson_router,
    custom_connector_sales_rep_assignment_router,
    custom_connector_cust_ledger_entry_router,
    custom_connector_detailed_cust_ledger_entry_router,
    custom_connector_gl_entry_router,
    custom_connector_bank_account_ledger_entry_router,
    custom_connector_sales_cr_memo_header_router,
    custom_connector_sales_cr_memo_line_router,
    custom_connector_sales_document_header_router,
    custom_connector_sales_document_line_router,
    custom_connector_gen_journal_line_router,
    custom_connector_return_receipt_header_router,
    custom_connector_purch_rcpt_header_router,
    custom_connector_purch_rcpt_line_router,
    food_router,
)
from src.services.send_mail import notify_error

tags_metadata = [
    {
        "name": "Business Central",
        "description": "Business Central data endpoints — brands, contacts, dimensions, and companies.",
    },
    {
        "name": "BC Sales Orders",
        "description": "Business Central Sales Order CRUD endpoints (api/v2.0).",
    },
    {
        "name": "BC Items",
        "description": "Business Central Item CRUD endpoints.",
    },
    {
        "name": "BC Customers",
        "description": "Business Central Customer CRUD endpoints.",
    },
    {
        "name": "BC Sales Credit Memos",
        "description": "Business Central Sales Credit Memo CRUD endpoints.",
    },
    {
        "name": "BC RGMC Retail Customers",
        "description": "RGMC custom API — Retail Customer CRUD endpoints (Pag50200, api/rgmc/rgmccustom/v1.0).",
    },
    {
        "name": "BC RGMC Sales Return Orders",
        "description": "RGMC custom API — Sales Return Order and Lines CRUD endpoints (Pag50201/Pag50202).",
    },
    {
        "name": "BC RGMC Contacts",
        "description": "RGMC custom API — Contact CRUD endpoints (Pag50203), including picture and brand tags.",
    },
    {
        "name": "BC Item Categories",
        "description": "Business Central Item Category CRUD endpoints.",
    },
    {
        "name": "BC RGMC Items",
        "description": "RGMC custom API — Item read endpoints (Pag50205).",
    },
    {
        "name": "BC RGMC Item Families",
        "description": "RGMC custom API — Item Family read endpoints (Pag50206).",
    },
    {
        "name": "BC RGMC Item Prices",
        "description": "RGMC custom API — Item Price read endpoints (Pag50210).",
    },
    {
        "name": "BC RGMC Item Prices v2",
        "description": "RGMC custom API v2.0 — Item Price CRUD endpoints (Pag50210, api/rgmc/rgmccustom/v2.0).",
    },
    {
        "name": "BC RGMC Item Prices v3",
        "description": "RGMC custom API v3.0 — Item Price read endpoints (Pag50318, api/rgmc/rgmccustom/v3.0). Returns one current price per product.",
    },
    {
        "name": "BC RGMC Sales Orders",
        "description": "RGMC custom API — Sales Order and Lines CRUD endpoints (Pag50216/Pag50217).",
    },
    {
        "name": "BC RGMC Company Settings v2",
        "description": "RGMC custom API v2.0 — Company Settings read and update endpoints (Pag50492, api/rgmc/rgmccustom/v2.0/companies({id})/companySettings).",
    },
    {
        "name": "BC RGMC Customers v2",
        "description": "RGMC custom API v2.0 — Customer CRUD endpoints (api/rgmc/rgmccustom/v2.0/companies({id})/customers).",
    },
    {
        "name": "BC RGMC Retail Customers v2",
        "description": "RGMC custom API v2.0 — Retail Customer CRUD endpoints (Pag50307, api/rgmc/rgmccustom/v2.0).",
    },
    {
        "name": "BC RGMC Contacts v2",
        "description": "RGMC custom API v2.0 — Contact CRUD endpoints (Pag50308), including picture (Pag50309) and brand tags (Pag50312).",
    },
    {
        "name": "BC RGMC Items v2",
        "description": "RGMC custom API v2.0 — Item read endpoints (Pag50310).",
    },
    {
        "name": "BC RGMC Item Families v2",
        "description": "RGMC custom API v2.0 — Item Family read endpoints (Pag50311).",
    },
    {
        "name": "BC RGMC Sales Return Orders v2",
        "description": "RGMC custom API v2.0 — Sales Return Order and Lines CRUD endpoints (Pag50313/Pag50314).",
    },
    {
        "name": "BC RGMC Sales Orders v2",
        "description": "RGMC custom API v2.0 — Sales Order and Lines CRUD endpoints (Pag50315/Pag50316).",
    },
    {
        "name": "BC RGMC Warehouse Activities v2",
        "description": "RGMC custom API v2.0 — Warehouse Activity Header and Lines CRUD endpoints (Pag50351/Pag50352).",
    },
    {
        "name": "BC RGMC Price List Headers v2",
        "description": "RGMC custom API v2.0 — Price List Header read endpoints (Pag50320, api/rgmc/rgmccustom/v2.0). Includes custom itemFamilyCode field (TableExt 50455).",
    },
    {
        "name": "Internal",
        "description": "Internal endpoints for Cloud Scheduler / Cloud Tasks. Require the `X-Task-Secret` header.",
    },
    {
        "name": "Session History",
        "description": "Persistent consignment session records in Firestore (session_history_{env}), "
                       "written by the webapp after every submission. POST/GET are called by the app "
                       "itself; verify-all publishes a worker-pool job (see Internal) that checks every "
                       "record against BC and flags the ones that don't actually exist there.",
    },
    {
        "name": "Deferred Results",
        "description": "Poll for results of slow requests that were deferred with a 202 response. "
                       "Use GET /deferred/{key} to check status and retrieve data once ready.",
    },
    {
        "name": "BC Custom Extended — LS Central Transactions",
        "description": "RGMC custom API v2.0 — LS Central transaction endpoints (Pag50322–50324): "
                       "Transaction Headers, Transaction Sales Entries, Transaction Payment Entries.",
    },
    {
        "name": "BC Custom Extended — LS Central Retail Setup",
        "description": "RGMC custom API v2.0 — LS Central retail setup endpoints (Pag50325–50326, 50335–50336): "
                       "Tender Type Setups, Stores, Retail Product Groups, Tender Types.",
    },
    {
        "name": "BC Custom Extended — Transfer Orders",
        "description": "RGMC custom API v2.0 — Transfer order endpoints (Pag50327–50332): "
                       "Transfer Headers, Transfer Lines, Transfer Shipment Headers, "
                       "Transfer Shipment Lines, Transfer Receipt Headers, Transfer Receipt Lines.",
    },
    {
        "name": "BC Custom Extended — Sales Archives",
        "description": "RGMC custom API v2.0 — Sales archive endpoints (Pag50333–50334): "
                       "Sales Header Archives and Sales Line Archives.",
    },
    {
        "name": "BC Custom Extended — Returns",
        "description": "RGMC custom API v2.0 — Returns endpoints (Pag50337–50338): "
                       "Return Shipment Lines and Return Receipt Lines.",
    },
    {
        "name": "BC Custom Extended — Inventory",
        "description": "RGMC custom API v2.0 — Inventory endpoints (Pag50339): Item Ledger Entries. "
                       "List endpoint reads from Firestore (synced via routine-sync / sync-item-ledger-entries). "
                       "Single-record GET still fetches live from BC. "
                       "Extended by RGMC Item Ledger Entry Ext (TableExt 50456). "
                       "Note: `intrastatArea` maps to BC column `Area` (renamed due to AL reserved keyword).",
    },
    {
        "name": "BC Custom Extended — Sales Shipments",
        "description": "RGMC custom API v2.0 — Sales shipment endpoints (Pag50340): Sales Shipment Lines.",
    },
    {
        "name": "BC Custom Extended — SO Buffer Reconciliation",
        "description": "Manual SO-import buffer reconciliation for the sbic-manual-trigger-page UI: reads "
                       "rgmc-worker-pool's Firestore so_buffer_{env} collection and persists manual "
                       "SKU/branch/customer links to so_buffer_overrides_{env}. Overrides are not yet "
                       "consumed by rgmc-worker-pool's reprocess logic — see the router module docstring.",
    },
    {
        "name": "BC RGMC Ship-To Addresses v2",
        "description": "RGMC custom API v2.0 — Ship-To Address read/search endpoints (Pag50350, read-only in BC).",
    },
    {
        "name": "BC RGMC Item References v2",
        "description": "RGMC custom API v2.0 — Item Reference read endpoints (Pag50349, read-only in BC), filterable by itemNo and referenceType.",
    },
    {
        "name": "BC RGMC AI Lookup Names v2",
        "description": "RGMC custom API v2.0 — AI Lookup Name read endpoints (Pag50302, read-only in BC), filterable by customerNumber and searchable by name.",
    },
    {
        "name": "BC RGMC AI Lookup Branch Names v2",
        "description": "RGMC custom API v2.0 — AI Lookup Branch Name read endpoints (Pag50305, read-only in BC), filterable by customerNumber and shipToCode, searchable by name.",
    },
    {
        "name": "SBIC Food & Beverages Consignment",
        "description": "Dedicated router for the SBIC Consignment Webapp - Food And Beverages. Every endpoint "
                       "reads live from Business Central, bounded to one page via native $top/$skip/$count "
                       "(rgmc_v2_list_table_live) — none of it touches the in-process/GCS/Firestore caches "
                       "the garments-app routers above use. Companies are filtered by foodConsignmentVisible, "
                       "customers by chain=true, and order submission is a direct synchronous create "
                       "(no Cloud Tasks queue) with the user-entered Order No. mapped to externalDocumentNo.",
    },
]

_EXTENDED_TAGS = {
    "BC Custom Extended — LS Central Transactions",
    "BC Custom Extended — LS Central Retail Setup",
    "BC Custom Extended — Transfer Orders",
    "BC Custom Extended — Sales Archives",
    "BC Custom Extended — Returns",
    "BC Custom Extended — Inventory",
    "BC Custom Extended — Sales Shipments",
}

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Warm the per-company GCS blobs (family catalogs + price list headers) so the first
    # sync after a cold start is served from memory. Daemon threads — never delays startup.
    from src import config as _cfg
    from src.services import gcs_catalog as _gcs
    from src.services.price_firestore_service import warmup_price_list_cache

    def _warm(company_name: str) -> None:
        try:
            warmup_price_list_cache(company_name)
            _gcs.warm_company(company_name)
        except Exception as exc:
            logger.warning(f"Startup warmup failed for {company_name!r}: {exc}")

    companies = [c.strip() for c in _cfg.BC_COMPANIES.split(",") if c.strip()] if _cfg.BC_COMPANIES else [_cfg.BC_COMPANY]
    for _company in companies:
        threading.Thread(target=_warm, args=(_company,), daemon=True, name=f"warmup-{_company}").start()
    yield


try:
    revision = config.revision_code
    api = FastAPI(
        title=f"RGMC BC API (Release - {revision})",
        docs_url="/swagger",
        version=config.__version__,
        openapi_tags=tags_metadata,
        lifespan=lifespan,
        # orjson serialises the multi-MB catalog/contacts payloads several times faster
        # than the stdlib encoder and releases the GIL while doing it.
        default_response_class=ORJSONResponse,
    )
    api.add_middleware(
        CORSMiddleware,
        allow_origins=config.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @api.exception_handler(ServiceWarmingError)
    async def service_warming_handler(request: Request, exc: ServiceWarmingError):
        return JSONResponse(
            status_code=503,
            content={"detail": str(exc)},
            headers={"Retry-After": "15"},
        )
    api.include_router(healthrouter)
    api.include_router(bc_router)
    api.include_router(sales_order_router)
    api.include_router(item_router)
    api.include_router(customer_router)
    api.include_router(sales_credit_memo_router)
    api.include_router(retail_customer_router)
    api.include_router(sales_return_order_router)
    api.include_router(rgmc_contact_router)
    api.include_router(item_category_router)
    api.include_router(rgmc_item_router)
    api.include_router(rgmc_item_family_router)
    api.include_router(rgmc_item_price_router)
    api.include_router(rgmc_item_price_v2_router)
    api.include_router(rgmc_item_price_v3_router)
    api.include_router(rgmc_sales_order_router)
    api.include_router(rgmc_company_v2_router)
    api.include_router(rgmc_customer_v2_router)
    api.include_router(rgmc_retail_customer_v2_router)
    api.include_router(rgmc_contact_v2_router)
    api.include_router(rgmc_item_v2_router)
    api.include_router(rgmc_item_family_v2_router)
    api.include_router(rgmc_sales_return_order_v2_router)
    api.include_router(rgmc_sales_order_v2_router)
    api.include_router(rgmc_warehouse_activity_v2_router)
    api.include_router(rgmc_pull_out_header_router)
    api.include_router(rgmc_pull_out_line_router)
    api.include_router(task_router)
    api.include_router(item_price_firestore_router)
    api.include_router(rgmc_price_list_header_router)
    api.include_router(deferred_router)
    api.include_router(test_router)
    api.include_router(bc_custom_extended_router)
    api.include_router(session_history_router)
    api.include_router(so_buffer_router)
    api.include_router(bq_lookup_report_router)
    api.include_router(rgmc_ship_to_v2_router)
    api.include_router(rgmc_item_reference_v2_router)
    api.include_router(rgmc_ai_lookup_name_v2_router)
    api.include_router(rgmc_ai_lookup_branch_name_v2_router)
    api.include_router(custom_connector_item_attributes_router)
    api.include_router(custom_connector_return_receipt_line_router)
    api.include_router(custom_connector_transaction_header_router)
    api.include_router(custom_connector_transaction_sales_entry_router)
    api.include_router(custom_connector_trans_payment_entry_router)
    api.include_router(custom_connector_bin_router)
    api.include_router(custom_connector_warehouse_entry_router)
    api.include_router(custom_connector_customer_location_router)
    api.include_router(custom_connector_retail_product_group_extended_router)
    api.include_router(custom_connector_sales_shipment_header_router)
    api.include_router(custom_connector_sales_header_archive_router)
    api.include_router(custom_connector_deleted_sales_doc_router)
    api.include_router(custom_connector_sales_invoice_header_router)
    api.include_router(custom_connector_sales_invoice_line_router)
    api.include_router(custom_connector_sales_order_header_router)
    api.include_router(custom_connector_sales_order_line_router)
    api.include_router(custom_connector_ship_to_address_router)
    api.include_router(custom_connector_item_unit_of_measure_router)
    api.include_router(custom_connector_item_reference_router)
    api.include_router(custom_connector_customer_classification_router)
    api.include_router(custom_connector_salesperson_router)
    api.include_router(custom_connector_sales_rep_assignment_router)
    api.include_router(custom_connector_cust_ledger_entry_router)
    api.include_router(custom_connector_detailed_cust_ledger_entry_router)
    api.include_router(custom_connector_gl_entry_router)
    api.include_router(custom_connector_bank_account_ledger_entry_router)
    api.include_router(custom_connector_sales_cr_memo_header_router)
    api.include_router(custom_connector_sales_cr_memo_line_router)
    api.include_router(custom_connector_sales_document_header_router)
    api.include_router(custom_connector_sales_document_line_router)
    api.include_router(custom_connector_gen_journal_line_router)
    api.include_router(custom_connector_return_receipt_header_router)
    api.include_router(custom_connector_purch_rcpt_header_router)
    api.include_router(custom_connector_purch_rcpt_line_router)
    api.include_router(food_router)


except Exception as e:
    logger.error(f"Error initializing FastAPI: {e}")
    raise e


@api.get("/openapi-extended.json", include_in_schema=False)
def openapi_extended_schema():
    """Filtered OpenAPI schema — BC Custom Extended endpoints only."""
    schema = copy.deepcopy(api.openapi())
    filtered_paths = {}
    for path, methods in schema.get("paths", {}).items():
        filtered_methods = {
            method: op
            for method, op in methods.items()
            if isinstance(op, dict) and any(t in _EXTENDED_TAGS for t in op.get("tags", []))
        }
        if filtered_methods:
            filtered_paths[path] = filtered_methods
    schema["paths"] = filtered_paths
    schema["tags"] = [t for t in schema.get("tags", []) if t.get("name") in _EXTENDED_TAGS]
    schema["info"]["title"] = "RGMC BC API — Custom Extended Endpoints"
    schema["info"]["description"] = (
        "GET endpoints for new BC custom entities (Pag50322–50340): "
        "LS Central Transactions, LS Central Retail Setup, Transfer Orders, "
        "Sales Archives, Returns, Inventory, and Sales Shipments. "
        "All routes proxy to api/rgmc/rgmccustom/v2.0."
    )
    return JSONResponse(content=schema)


@api.get("/swagger-extended", include_in_schema=False)
def swagger_extended_ui():
    """Swagger UI scoped to BC Custom Extended endpoints (Pag50322–50340)."""
    return get_swagger_ui_html(
        openapi_url="/openapi-extended.json",
        title="RGMC BC API — Custom Extended Endpoints",
    )


class ErrorEmailMiddleware:
    """Email the developer the body of any 500/502 response.

    Pure ASGI: the response bytes pass straight through to the client; only for a
    500/502 status is the (small) body copied into a buffer for the email. The previous
    BaseHTTPMiddleware version re-streamed every response through an in-memory channel,
    which cost a full extra copy of each multi-MB catalog response.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        status_code = 0
        chunks: list[bytes] = []

        async def send_wrapper(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            elif message["type"] == "http.response.body" and status_code in (500, 502):
                chunks.append(message.get("body", b""))
                if not message.get("more_body", False):
                    request = Request(scope)
                    client_ip = request.headers.get("X-Forwarded-For") or (
                        request.client.host if request.client else ""
                    )
                    threading.Thread(
                        target=notify_error,
                        args=(request.method, str(request.url), status_code,
                              b"".join(chunks).decode("utf-8", errors="replace"), client_ip),
                        daemon=True,
                    ).start()
            await send(message)

        await self.app(scope, receive, send_wrapper)


api.add_middleware(ErrorEmailMiddleware)

# Added last → outermost middleware, so it sees the plain-text body. Level 6 is ~2x
# faster than the default 9 for the same payloads at ~1% larger output. Responses that
# already carry Content-Encoding (the pre-compressed family catalogs) pass through untouched.
api.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)



@api.get("/index")
def index():
    return {"status": "BC API is running"}

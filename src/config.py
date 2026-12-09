import os

__version__ = os.getenv("API_TAG_VERSION", "0.1.0")
__project_id__ = os.getenv("PROJECT_ID", "RGMC0001")

BC_CLIENT_ID = os.getenv("BC_CLIENT_ID", "")
BC_CLIENT_SECRET = os.getenv("BC_CLIENT_SECRET", "")
BC_TENANT_ID = os.getenv("BC_TENANT_ID", "")
BC_SCOPE = os.getenv("BC_SCOPE", "https://api.businesscentral.dynamics.com/.default")
BC_AUTH_URL = os.getenv("BC_AUTH_URL", f"https://login.microsoftonline.com/{os.getenv('BC_TENANT_ID', '')}/oauth2/v2.0/token")

GCP_ENV = os.getenv("GCP_ENV", "Staging")  # "Production" or "Staging" — namespaces GCS blob paths, and below

# BC_ENVIRONMENT is derived from GCP_ENV, not its own independent env var — a
# single source of truth so a deployment can never end up with the two
# mismatched (e.g. a Production Cloud Run deploy silently reading BC's UAT
# sandbox because BC_ENVIRONMENT was set, or left unset, separately).
BC_ENVIRONMENT = "Production" if GCP_ENV.strip().lower() == "production" else "UAT"
BC_COMPANY = os.getenv("BC_COMPANY", "CGI")
# Comma-separated list of companies to preload at startup (e.g. "RGMC,CGI").
# Falls back to BC_COMPANY if not set.
BC_COMPANIES = os.getenv("BC_COMPANIES", "")

_cors_raw = os.getenv("CORS_ORIGINS", "*")
CORS_ORIGINS: list = [o.strip() for o in _cors_raw.split(",") if o.strip()]

revision_code = os.environ.get("K_REVISION", "00001")

# Layer 2D — Cloud Tasks async queues
GCP_PROJECT_ID = os.getenv("GCP_PROJECT_ID", "")
CLOUD_TASKS_LOCATION = os.getenv("CLOUD_TASKS_LOCATION", "")
CLOUD_TASKS_ORDER_QUEUE = os.getenv("CLOUD_TASKS_ORDER_QUEUE", "bc-order-queue")
CLOUD_TASKS_SYNC_QUEUE = os.getenv("CLOUD_TASKS_SYNC_QUEUE", "bc-sync-queue")

# Pub/Sub topics (for publishing to the worker pool)
PUBSUB_SYNC_TOPIC = os.getenv("PUBSUB_SYNC_TOPIC", "rgmc-sync")
BC_API_URL = os.getenv("BC_API_URL", "")
TASK_SECRET = os.getenv("TASK_SECRET", "")

# Cloud Storage catalog persistence (Layer 2B)
GCS_CATALOG_BUCKET = os.getenv("GCS_CATALOG_BUCKET", "")

# Error notification email (leave blank to disable)
developer_email = os.getenv("DEVELOPER_EMAIL", "")
smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
smtp_port = int(os.getenv("SMTP_PORT", "587"))
smtp_user = os.getenv("SMTP_USER", "")
smtp_password = os.getenv("SMTP_PASSWORD", "")

# Legacy email settings (used by send_mail.send_mail)
mail_recipient = os.getenv("MAIL_RECIPIENT", "")
mail_sender = os.getenv("MAIL_SENDER", "")
mail_password = os.getenv("MAIL_PASSWORD", "")
mail_port = int(os.getenv("MAIL_PORT", "587"))
mail_server = os.getenv("MAIL_SERVER", "smtp.gmail.com")

"""Settings, read from environment variables (prefix FP_) or a .env file."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FP_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./fieldpulse.db"
    jwt_secret: str = "change-me-in-production"
    access_token_minutes: int = 60
    refresh_token_days: int = 30

    # ERPNext connection (backend -> ERPNext only; phones never see these)
    erp_url: str = "http://localhost:8080"
    erp_host_header: str | None = None  # e.g. erp.khakicare.com when calling erp-frontend:8080
    erp_api_key: str = ""
    erp_api_secret: str = ""
    erp_company: str = ""
    erp_timeout_seconds: float = 30.0
    # Field on Lead that stores our client id (custom field, unique). Sales Orders use po_no.
    erp_lead_client_field: str = "ff_client_id"
    erp_lead_source: str = "Field Visit"

    media_dir: str = "./media"
    max_selfie_bytes: int = 400_000
    push_max_attempts: int = 8


settings = Settings()

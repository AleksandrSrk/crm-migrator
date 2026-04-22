from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "CRM Migrator"
    DEBUG: bool = True

    AMOCRM_BASE_URL: str
    # Legacy / scripts compatibility:
    # - migration scripts use AMOCRM_ACCESS_TOKEN
    # - app code originally used AMOCRM_TOKEN
    AMOCRM_TOKEN: str | None = None
    AMOCRM_ACCESS_TOKEN: str | None = None
    AMOCRM_CLIENT_ID: str | None = None
    AMOCRM_CLIENT_SECRET: str | None = None
    AMOCRM_REFRESH_TOKEN: str | None = None
    AMOCRM_REDIRECT_URI: str | None = None
    # Our webhook receiver secret (optional). If set, amo webhook destination should include ?secret=...
    AMOCRM_WEBHOOK_SECRET: str | None = None
    # Optional: amo user id for X-Context-User-ID (see amo OAuth "scopes" docs). Use an admin
    # user id if API calls should run with that user's rights (e.g. task delete).
    AMOCRM_API_CONTEXT_USER_ID: int | None = None

    # Private integration (widget) metadata (optional; for future validation/webhooks)
    AMOCRM_WIDGET_INTEGRATION_ID: str | None = None
    AMOCRM_WIDGET_SECRET_KEY: str | None = None

    BITRIX_BASE_URL: str
    BITRIX_WEBHOOK: str

    DB_HOST: str
    DB_PORT: int
    DB_NAME: str
    DB_USER: str
    DB_PASSWORD: str

    # Widget backend auth (simple API key)
    WIDGET_API_KEY: str = "dev"
    # Public base URL (ngrok / real domain) used for OAuth callback hints
    WIDGET_PUBLIC_BASE_URL: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()

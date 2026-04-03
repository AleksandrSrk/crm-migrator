from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "CRM Migrator"
    DEBUG: bool = True

    AMOCRM_BASE_URL: str
    AMOCRM_TOKEN: str

    BITRIX_BASE_URL: str
    BITRIX_WEBHOOK: str

    DB_HOST: str
    DB_PORT: int
    DB_NAME: str
    DB_USER: str
    DB_PASSWORD: str

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8"
    )


settings = Settings()

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Sem valor padrao: a senha do banco nao pode estar no codigo.
    database_url: str
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    cmed_auto_sync: bool = True
    # Vazio desativa as rotas de escrita.
    admin_api_token: SecretStr = SecretStr("")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        if not value:
            raise ValueError("Defina DATABASE_URL (veja backend/.env.example)")

        for prefixo in ("postgresql://", "postgres://"):
            if value.startswith(prefixo):
                return value.replace(prefixo, "postgresql+psycopg://", 1)

        return value


settings = Settings()

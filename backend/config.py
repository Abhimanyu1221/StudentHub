
import os
import secrets
from pydantic import model_validator, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    # Application configuration
    PROJECT_NAME: str = "StudentHub — Fergusson College (Autonomous), Pune"
    API_V1_STR: str = "/api"
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./studenthub.db")
    JWT_SECRET: str = secrets.token_urlsafe(48)
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    ENVIRONMENT: str = "development"
    DEMO_SEED: bool = False

    # Network and security configuration
    CORS_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000"
    ]
    CORS_ALLOW_CREDENTIALS: bool = False

    TRUSTED_HOSTS: list[str] = [
        "127.0.0.1",
        "localhost",
        "testserver"
    ]

    APP_BASE_URL: str = os.getenv(
        "APP_BASE_URL",
        "http://127.0.0.1:8000"
    )

    # Account / email verification
    REQUIRE_EMAIL_VERIFICATION: bool = True
    EMAIL_VERIFY_TOKEN_MINUTES: int = 60 * 24
    PASSWORD_RESET_TOKEN_MINUTES: int = 30

    # SMTP configuration
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "no-reply@studenthub.local"
    SMTP_STARTTLS: bool = True
    SMTP_SSL: bool = False
    SMTP_TIMEOUT_SECONDS: int = 10

    # Brevo Email API
    BREVO_API_KEY: str = ""
    BREVO_SENDER_EMAIL: str = ""
    BREVO_SENDER_NAME: str = "StudentHub"

    # Supabase Cloud Storage
    SUPABASE_URL: str = ""
    SUPABASE_SECRET_KEY: str = ""
    SUPABASE_STORAGE_BUCKET: str = "studenthub-uploads"

    # Upload configuration
    UPLOAD_DIR: str = os.getenv("UPLOAD_DIR", "uploads")
    MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024
    UPLOAD_QUOTA_PER_USER: int = 100

    # Malware scanning
    MALWARE_SCAN_ENABLED: bool = False
    CLAMAV_HOST: str = ""
    CLAMAV_PORT: int = 3310
    CLAMAV_TIMEOUT_SECONDS: int = 15

    # Rate limiting
    LOGIN_ATTEMPTS_PER_MINUTE: int = 10
    UPLOADS_PER_HOUR: int = 30
    SUBMISSIONS_PER_HOUR: int = 20
    PASSWORD_RESET_PER_HOUR: int = 5

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_origins(cls, value):
        if isinstance(value, str):
            return [
                v.strip()
                for v in value.split(",")
                if v.strip()
            ]
        return value

    @field_validator("TRUSTED_HOSTS", mode="before")
    @classmethod
    def parse_hosts(cls, value):
        if isinstance(value, str):
            return [
                v.strip()
                for v in value.split(",")
                if v.strip()
            ]
        return value

    @model_validator(mode="after")
    def validate_production(self):

        if self.ENVIRONMENT == "production":

            if (
                self.DEMO_SEED
                or "JWT_SECRET" not in self.model_fields_set
                or len(self.JWT_SECRET) < 32
            ):
                raise ValueError(
                    "Production requires an explicit strong JWT_SECRET "
                    "and disabled demo seeding"
                )

            if self.DATABASE_URL.startswith("sqlite"):
                raise ValueError(
                    "Production requires PostgreSQL"
                )

            if "*" in self.CORS_ORIGINS:
                raise ValueError(
                    "Production CORS must list explicit origins, not a wildcard"
                )

        return self

    model_config = SettingsConfigDict(
        case_sensitive=True,
        env_file=".env",
        extra="ignore"
    )


settings = Settings()

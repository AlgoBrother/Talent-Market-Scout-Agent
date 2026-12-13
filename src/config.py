from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    google_api_key: str = ""
    gemini_model: str = ""

    adzuna_app_id: str = ""
    adzuna_app_key: str = ""

    checkpoint_db_path: str = "data/checkpoints.db"
    log_level: str = "INFO"

    # Domain thresholds (centralized so they are easy to explain and test)
    min_postings_threshold: int = 12 # Minimum number of postings to consider a domain for analysis
    max_search_retries: int = 2 # Maximum number of retries for search queries before giving up
    analysis_batch_size: int = 150  # Safely under 200-posting batch requirement

    def ensure_data_dir(self) -> Path:
        db_path = Path(self.checkpoint_db_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        return db_path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
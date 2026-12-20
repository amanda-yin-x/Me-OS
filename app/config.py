from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Literal
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')
    hosted: bool = False
    database_url: str = 'sqlite:///./data/workspace.db'
    data_dir: Path = Path('data')
    capture_inbox_dir: str = ''
    capture_archive_dir: Path = Path('data/captures')
    llm_mode: Literal['disabled','ollama'] = 'disabled'
    ollama_base_url: str = 'http://127.0.0.1:11434'
    ollama_model: str = ''
    ollama_timeout: int = 120
    ollama_context: int = 8192
    ollama_output: int = 1600
    karakeep_base_url: str = ''
    karakeep_api_key: str = ''
    app_username: str = 'amanda'
    app_password: str = ''
    app_auth_disabled: bool = False
    user_timezone: str = 'America/Vancouver'
    job_max_attempts: int = 3
    job_lease_seconds: int = 300
    worker_poll_seconds: int = 5
    transcription_engine: Literal['disabled','whisper','whisper_cpp'] = 'disabled'
    whisper_binary: str = ''
    whisper_model_path: str = ''
    ffmpeg_binary: str = ''
    transcription_timeout: int = 180
    transcription_max_seconds: int = 180
settings = Settings()

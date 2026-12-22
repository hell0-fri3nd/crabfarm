
from pathlib import Path
from typing import Self

from pydantic import BaseModel, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# api/app/core/config.py -> repo root
ROOT_DIR = Path(__file__).resolve().parents[3]

type ThresholdBand = tuple[float | None, float | None]


class SensorThresholdConfig(BaseModel):
    """Inclusive [low, high] bands for one water sensor; null means no limit on that side."""

    warning: tuple[ThresholdBand, ...] = ()
    danger: tuple[ThresholdBand, ...] = ()

    @model_validator(mode="after")
    def check_bands(self) -> Self:
        for low, high in (*self.warning, *self.danger):
            if low is not None and high is not None and low >= high:
                raise ValueError(f"Threshold band [{low}, {high}] must go from low to high")
        return self


class Settings(BaseSettings):
    
    project_name: str
    api_prefix: str
    secret_key: str
    database_uri: str
    
    jwt_secret_key: str
    jwt_algorithm: str
    jwt_access_token_expire_minutes: int = 15
    jwt_refresh_token_expire_days: int = 1
    jwt_refresh_token_remember_me_days: int = 7

    auth_rate_limit: int = Field(default=10, ge=1)
    auth_rate_limit_window_seconds: int = Field(default=60, ge=1)

    # Off until a feature needs the broker (live SSE streams); detection doesn't use it
    rabbitmq_enabled: bool = False
    rabbitmq_host: str = "localhost"
    rabbitmq_port: int = 5672
    rabbitmq_user: str = "guest"
    rabbitmq_password: str = "guest"
    rabbitmq_vhost: str = "/"

    sse_heartbeat_seconds: int = Field(default=15, ge=1)
    sse_client_queue_size: int = Field(default=100, ge=1)

    # Built-in Ultralytics name (downloaded into yolo_weights_dir) or a path to custom weights
    yolo_weights: str = "yolo11s.pt"
    yolo_weights_dir: str = "ml/models"
    yolo_classes: list[str] | None = None
    yolo_image_size: int = Field(default=640, ge=32)
    yolo_confidence: float = Field(default=0.3, gt=0, lt=1)
    yolo_device: str = "cpu"
    yolo_threads: int = Field(default=2, ge=1)

    detection_ticket_seconds: int = Field(default=30, ge=5)
    detection_auth_timeout_seconds: int = Field(default=5, ge=1)
    detection_max_frame_bytes: int = Field(default=600_000, ge=10_000)
    detection_max_sessions: int = Field(default=4, ge=1)
    detection_ticket_rate_limit: int = Field(default=30, ge=1)
    detection_allowed_origins: list[str] = ["http://localhost:3000"]
    # Width in mm: the crab's sticker (its QR is 0.62 of the sticker's width) is the scale when its QR is in view;
    # otherwise the fixed stand and the camera's field of view across its long side
    detection_sticker_mm: float = Field(default=30.0, gt=0, le=500)
    # Lens to the TOP of the measured object (the crab's shell), not the tray: a closer surface reads bigger
    detection_camera_distance_mm: float = Field(default=304.8, gt=0, le=5000)
    # Calibrated on the farm's stand camera: a phone ~164.1 mm long (162.2-166) read 180 mm at 55.7 deg
    # -> 2*atan(tan(27.85)*164.1/180); recalibrate with the "How this width was computed" panel if the camera changes
    detection_camera_fov_deg: float = Field(default=51.4, gt=1, lt=179)
    # Fixed correction added to every width after scaling (negative trims); -5 matched the stand test phone
    detection_width_offset_mm: float = Field(default=-5.0, ge=-100, le=100)

    # Versioned growth checkpoints + current.json (the served one), relative to api/ unless absolute (ADR-0004)
    farm_time_zone: str = "Asia/Manila"
    forecast_model_dir: str = "ml/models/growth"
    forecast_history_days: int = Field(default=14, ge=2)
    forecast_horizon_days: int = Field(default=7, ge=1, le=7)
    forecast_min_logged_days: int = Field(default=7, ge=2)
    forecast_reload_seconds: float = Field(default=60, ge=0)
    forecast_retrain_min_new_days: int = Field(default=28, ge=0)
    forecast_retrain_min_scored_crabs: int = Field(default=3, ge=1)
    forecast_keep_models: int = Field(default=5, ge=1)
    # A lock older than this belongs to a training that died, so the next one may take it over
    forecast_training_timeout_minutes: int = Field(default=30, ge=1)
    forecast_status_poll_seconds: float = Field(default=5, gt=0)
    dashboard_poll_seconds: float = Field(default=3, gt=0)
    # A schedule still runs this long after its time (a worker restart), never later, so a late feed can't surprise anyone
    feeding_run_grace_minutes: int = Field(default=10, ge=1, le=60)
    feeding_check_seconds: float = Field(default=15, gt=0, le=60)
    forecast_status_refresh_seconds: float = Field(default=60, gt=0)

    water_threshold_temperature: SensorThresholdConfig = SensorThresholdConfig(
        warning=((24.1, 24.5), (35.1, 35.5)),
        danger=((None, 24.1), (35.5, None)),
    )
    water_threshold_ph: SensorThresholdConfig = SensorThresholdConfig(
        warning=((7.1, 7.4), (9.1, 9.5)),
        danger=((None, 7.1), (9.5, None)),
    )
    water_threshold_salinity: SensorThresholdConfig = SensorThresholdConfig(
        warning=((14.5, 14.9), (20.1, 20.5)),
        danger=((None, 14.5), (20.5, None)),
    )
    water_threshold_ammonia: SensorThresholdConfig = SensorThresholdConfig(
        warning=((1.0, 3.0),),
        danger=((3.0, None),),
    )
    water_threshold_turbidity: SensorThresholdConfig = SensorThresholdConfig(
        warning=((10, 20), (40, 50)),
        danger=((None, 10), (50, None)),
    )
    water_threshold_oxygen: SensorThresholdConfig = SensorThresholdConfig(
        warning=((4.5, 4.9), (12.1, 12.5)),
        danger=((0, 4.5), (12.5, None)),
    )

    water_sensor_log_interval_minutes: int = Field(default=30, ge=1, le=60)
    # Longer than the Dashboard's 10 s, so a Wi-Fi blip doesn't fill the audit trail
    device_offline_seconds: float = Field(default=30, gt=0)

    # Assistant LLM on DeepInfra's OpenAI-compatible endpoint; without a key /assistant/chat answers 503
    deepinfra_api_key: str = ""
    deepinfra_base_url: str = "https://api.deepinfra.com/v1/openai"
    deepinfra_chat_model: str = "deepseek-ai/DeepSeek-V4.1-Flash-1214"
    deepinfra_timeout_seconds: float = Field(default=60, gt=0)
    assistant_rate_limit: int = Field(default=20, ge=1)
    assistant_rate_limit_window_seconds: int = Field(default=60, ge=1)
    # Older messages leave the model's view, so a long chat costs the same as a short one
    assistant_history_messages: int = Field(default=30, ge=4)
    assistant_thread_idle_minutes: int = Field(default=120, ge=1)
    assistant_max_tool_rounds: int = Field(default=6, ge=1, le=20)
    assistant_table_rows: int = Field(default=50, ge=1, le=100)
    # How far back the farm snapshot looks for each crab's growth, and how long one snapshot is reused
    assistant_growth_days: int = Field(default=14, ge=2, le=90)
    assistant_snapshot_seconds: int = Field(default=60, ge=0)

    # Given to new and reset users; onboarding forces both to be changed on first sign-in
    default_user_password: str = Field(default="@HelloFriend1234", min_length=8, max_length=128)
    default_user_pin: str = Field(default="1234", pattern=r"^\d{4}$")

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )
    
settings = Settings()
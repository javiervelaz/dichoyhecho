"""Configuración del worker. Los topes de gasto no tienen default: si faltan, no arranca."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    service_token: str

    # Topes mensuales en USD (obligatorios, sin default a propósito)
    llm_monthly_cap_usd: float
    tts_monthly_cap_usd: float
    stt_monthly_cap_usd: float

    youtube_api_key: str = ""
    # Canales oficiales a vigilar: handles (@...) o ids (UC...), separados por coma
    yt_channels: str = "@diputados.argentina,UC1h8_HKc5wScqeRw1HV6a6w"
    # OAuth del canal propio. Las métricas usan un refresh token de solo lectura
    # (youtube.readonly + yt-analytics.readonly), distinto del que usará el publicador.
    youtube_oauth_client_id: str = ""
    youtube_oauth_client_secret: str = ""
    yt_analytics_refresh_token: str = ""
    data_dir: str = "/data"
    # Sitios con TLS antiguo: se acepta SECLEVEL=1 sin dejar de verificar el certificado
    legacy_tls_hosts: str = "votaciones.diputados.gob.ar,datos.hcdn.gob.ar"

    # Cloudflare R2 (sin default para las credenciales: el job falla si faltan)
    r2_account_id: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""
    r2_bucket: str = "dichoyhecho-media"

    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # ElevenLabs: voz clonada propia (PVC). Costo estimado para el tope mensual de TTS.
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""
    elevenlabs_model: str = "eleven_multilingual_v2"
    elevenlabs_stability: float = 0.5    # 0 = Creative, 1 = Robust (como el control de la web)
    elevenlabs_similarity: float = 0.8   # 0 = Low, 1 = High
    tts_usd_per_1k_chars: float = 0.30
    # Render (contenedor apps/render en la misma red de Docker) y publicación en YouTube
    render_url: str = "http://render:3000"
    yt_upload_refresh_token: str = ""   # scope youtube.upload, distinto del de métricas

    anthropic_api_key: str = ""
    model_fast: str = "claude-haiku-5-5"
    model_analysis: str = "claude-sonnet-5-5"


def load_settings() -> Settings:
    return Settings()  # lanza ValidationError si falta algo obligatorio

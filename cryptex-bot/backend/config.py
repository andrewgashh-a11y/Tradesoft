"""Конфигурация приложения — читает .env файл"""
import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    # Bybit
    BYBIT_API_KEY: str = os.getenv("BYBIT_API_KEY", "")
    BYBIT_API_SECRET: str = os.getenv("BYBIT_API_SECRET", "")
    BYBIT_TESTNET: bool = os.getenv("BYBIT_TESTNET", "true").lower() == "true"

    # OpenRouter
    OPENROUTER_API_KEY: str = os.getenv("OPENROUTER_API_KEY", "")
    OPENROUTER_URL: str = "https://openrouter.ai/api/v1/chat/completions"

    # Whale Alert
    WHALE_ALERT_API_KEY: str = os.getenv("WHALE_ALERT_API_KEY", "")

    # CryptoPanic
    CRYPTOPANIC_API_KEY: str = os.getenv("CRYPTOPANIC_API_KEY", "")

    # Telegram
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "")

    # Торговые параметры
    PAPER_BALANCE: float = float(os.getenv("PAPER_BALANCE", "200"))
    MAX_LEVERAGE: int = int(os.getenv("MAX_LEVERAGE", "5"))
    RISK_PER_TRADE_PERCENT: float = float(os.getenv("RISK_PER_TRADE_PERCENT", "1"))
    DAILY_STOP_PERCENT: float = float(os.getenv("DAILY_STOP_PERCENT", "3"))

    # Торгуемые пары
    TRADING_PAIRS: list = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"]

    # Таймфреймы для анализа
    TIMEFRAMES: list = ["1", "5", "15", "60", "240", "D"]

    # Режим работы: paper / live / paused
    TRADING_MODE: str = "paper"


settings = Settings()

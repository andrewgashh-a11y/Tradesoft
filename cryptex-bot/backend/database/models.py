"""SQLAlchemy модели базы данных"""
from sqlalchemy import Column, Integer, String, Float, DateTime, Text, Boolean
from sqlalchemy.orm import DeclarativeBase
from datetime import datetime


class Base(DeclarativeBase):
    pass


class Trade(Base):
    """Сделки — бумажные и реальные"""
    __tablename__ = "trades"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(20), nullable=False)
    direction = Column(String(10), nullable=False)          # long / short
    market_type = Column(String(10), nullable=False)        # spot / futures
    leverage = Column(Float, default=1.0)
    entry_price = Column(Float, nullable=False)
    exit_price = Column(Float, nullable=True)
    stop_loss = Column(Float, nullable=False)
    take_profit = Column(Float, nullable=False)
    size_usdt = Column(Float, nullable=False)
    pnl_usdt = Column(Float, default=0.0)
    pnl_percent = Column(Float, default=0.0)
    strategy_name = Column(String(50), nullable=False)
    ai_confidence = Column(Float, default=0.0)
    ai_reasoning = Column(Text, default="")
    whale_signal = Column(String(20), default="neutral")    # buy / sell / neutral
    news_sentiment = Column(String(20), default="neutral")  # bullish / bearish / neutral
    status = Column(String(20), default="open")             # open / closed / cancelled
    open_time = Column(DateTime, default=datetime.utcnow)
    close_time = Column(DateTime, nullable=True)
    close_reason = Column(String(50), default="")           # take_profit / stop_loss / trailing / manual
    max_drawdown = Column(Float, default=0.0)
    max_profit = Column(Float, default=0.0)
    mode = Column(String(10), default="paper")              # paper / live


class DailyStat(Base):
    """Ежедневная статистика"""
    __tablename__ = "daily_stats"

    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(String(10), nullable=False, unique=True)  # YYYY-MM-DD
    total_trades = Column(Integer, default=0)
    winning_trades = Column(Integer, default=0)
    losing_trades = Column(Integer, default=0)
    pnl_usdt = Column(Float, default=0.0)
    win_rate = Column(Float, default=0.0)
    profit_factor = Column(Float, default=0.0)
    max_drawdown = Column(Float, default=0.0)
    balance = Column(Float, default=0.0)
    mode = Column(String(10), default="paper")


class StrategyStat(Base):
    """Статистика по стратегиям"""
    __tablename__ = "strategy_stats"

    id = Column(Integer, primary_key=True, autoincrement=True)
    strategy_name = Column(String(50), nullable=False, unique=True)
    total_trades = Column(Integer, default=0)
    win_rate = Column(Float, default=0.0)
    profit_factor = Column(Float, default=0.0)
    avg_profit = Column(Float, default=0.0)
    avg_loss = Column(Float, default=0.0)
    best_trade = Column(Float, default=0.0)
    worst_trade = Column(Float, default=0.0)
    market_type = Column(String(10), default="futures")
    is_active = Column(Boolean, default=True)


class WhaleEvent(Base):
    """События китов"""
    __tablename__ = "whale_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.utcnow)
    symbol = Column(String(20), nullable=False)
    amount_usd = Column(Float, nullable=False)
    direction = Column(String(10), nullable=False)          # buy / sell
    exchange_from = Column(String(50), default="")
    exchange_to = Column(String(50), default="")
    impact_score = Column(Float, default=1.0)               # 1-10


class NewsEvent(Base):
    """Новостные события"""
    __tablename__ = "news_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.utcnow)
    title = Column(Text, nullable=False)
    source = Column(String(100), default="")
    sentiment = Column(String(20), default="neutral")       # bullish / bearish / neutral
    impact_score = Column(Float, default=1.0)               # 1-10
    symbols_affected = Column(Text, default="")             # JSON список тикеров
    url = Column(Text, default="")
    processed = Column(Boolean, default=False)


class AIAnalysisLog(Base):
    """Лог запросов к ИИ"""
    __tablename__ = "ai_analysis_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.utcnow)
    symbol = Column(String(20), nullable=False)
    timeframe_data = Column(Text, default="")               # JSON
    whale_data = Column(Text, default="")                   # JSON
    news_data = Column(Text, default="")                    # JSON
    decision = Column(String(20), default="no_trade")
    confidence = Column(Float, default=0.0)
    reasoning = Column(Text, default="")

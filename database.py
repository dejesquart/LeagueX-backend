"""
LeagueX Database — SQLite with SQLAlchemy
"""

from sqlalchemy import create_engine, Column, Integer, String, Float, Boolean, DateTime, Text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from datetime import datetime

DATABASE_URL = "sqlite:///./leaguex.db"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# ── Models ────────────────────────────────────────────────────────────────────

class User(Base):
    __tablename__ = "users"

    id            = Column(Integer, primary_key=True, index=True)
    telegram_id   = Column(String, unique=True, index=True, nullable=False)
    username      = Column(String, default="")
    full_name     = Column(String, default="")
    coins         = Column(Integer, default=0)
    total_coins   = Column(Integer, default=0)   # all-time earned
    total_taps    = Column(Integer, default=0)
    energy        = Column(Integer, default=500)
    level         = Column(Integer, default=1)

    # Referral
    referred_by   = Column(String, default=None)  # telegram_id of referrer
    ref_earned    = Column(Integer, default=0)     # coins earned from refs

    # Daily
    streak        = Column(Integer, default=0)
    best_streak   = Column(Integer, default=0)
    last_claim    = Column(String, default=None)   # date string YYYY-MM-DD
    total_daily   = Column(Integer, default=0)

    # Wallet
    wallet_address = Column(String, default=None)
    wallet_verified = Column(Boolean, default=False)
    wallet_bonus_claimed = Column(Boolean, default=False)

    # Meta
    created_at    = Column(DateTime, default=datetime.utcnow)
    last_seen     = Column(DateTime, default=datetime.utcnow)
    is_banned     = Column(Boolean, default=False)


class Referral(Base):
    __tablename__ = "referrals"

    id            = Column(Integer, primary_key=True, index=True)
    referrer_id   = Column(String, index=True)   # who shared the link
    referred_id   = Column(String, index=True)   # who joined
    bonus_coins   = Column(Integer, default=500)
    created_at    = Column(DateTime, default=datetime.utcnow)


class Transaction(Base):
    __tablename__ = "transactions"

    id            = Column(Integer, primary_key=True, index=True)
    telegram_id   = Column(String, index=True)
    type          = Column(String)   # tap, daily, referral, wallet_bonus, admin
    amount        = Column(Integer)
    note          = Column(String, default="")
    created_at    = Column(DateTime, default=datetime.utcnow)


# ── Init ───────────────────────────────────────────────────────────────────────

def init_db():
    Base.metadata.create_all(bind=engine)
    print("✅ Database initialized")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

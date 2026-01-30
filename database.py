import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

# Usa sqlite para pruebas locales si no hay postgres, o cambia según tu preferencia
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@db:5432/facturas")

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
import os
from dotenv import load_dotenv
from urllib.parse import quote_plus
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.ext.declarative import declarative_base

load_dotenv("/home/chatbotuser/Fastapi_imagebot/.env")

db_user = os.getenv("MYSQL_DB_USER")
db_password = os.getenv("MYSQL_DB_PASS")
database_name = os.getenv("DB_NAME")
db_pass = quote_plus(db_password)

engine = create_engine(f"mysql+pymysql://{db_user}:{db_pass}@localhost:3306/{database_name}")
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# DB Session dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

from fastapi import FastAPI
from routes import doc_handling, conversation_handling
from config.db import Base, engine
from sqlalchemy import inspect
from logger_config.config import setup_logger


logger = setup_logger()

app = FastAPI()
app.include_router(doc_handling.router, prefix = "/document", tags = ["Documents"])
app.include_router(conversation_handling.router, prefix = "/chat", tags = ["Documents"])

# Startup event to create database tables at application startup.
@app.on_event("startup")
def on_startup():
    inspector = inspect(engine)
    
    # Get existing tables from the database
    existing_tables = inspector.get_table_names()
    
    # Get all table names defined in the models
    model_tables = Base.metadata.tables.keys()
    
    # Check if all model tables exist in the database
    missing_tables = [table for table in model_tables if table not in existing_tables]
    
    if missing_tables:
        logger.info(f"Creating missing tables: {', '.join(missing_tables)}")
        # Create only the tables that don't exist
        Base.metadata.create_all(bind=engine)
        logger.info("Tables created successfully")
    else:
        logger.info("All database tables already exist. Skipping table creation.")

@app.get("/")
async def root():
    return {"message": "Welcome to FastAPI ImageBot!"}


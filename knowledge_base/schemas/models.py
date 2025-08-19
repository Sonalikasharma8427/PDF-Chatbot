from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime

# The models.py file is used to define the structure of the database tables.

class DocumentsBase(BaseModel):
    doc_id: int
    chatbot_id: int
    doc_title: str
    doc_path: str
    chroma_path: Optional[str] = None
    uploaded_at: datetime
    
    class Config:
        from_attributes = True

class DeleteDocuments(BaseModel):
    doc_id: int
    chatbot_id: int

    class Config:
        from_attributes = True


class StartChatRequest(BaseModel):
    chatbot_id: int
    question: str = Field(..., example="Please provide an introduction to this document.")
    chat_id: Optional[str] = Field(None, example="a1b2c3d4-e5f6-7890-1234-56789abcdef")

    class Config:
        from_attributes = True
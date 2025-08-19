from sqlalchemy import  Column, Integer, String
from config.db import Base
from sqlalchemy import DateTime
from sqlalchemy.orm import relationship
from datetime import datetime
from pytz import timezone

class Documents(Base):
    __tablename__ = 'documents'

    doc_id = Column(String(255), primary_key=True, index=True)
    chatbot_id = Column(Integer, nullable=False, index=True)
    doc_title = Column(String(255))
    doc_path = Column(String(255))
    chroma_path = Column(String(255))
    uploaded_at = Column(DateTime, default=datetime.now(timezone("Asia/Kolkata")))

    def __repr__(self):
        # return f"""Doc_id"{self.doc_id},"FileName"{self.doc_title},"Doc_path"{self.doc_path}"""
         return f"{{'doc_id': '{self.doc_id}','chatbot_id':'{self.chatbot_id}, 'doc_title': '{self.doc_title}', 'doc_path': '{self.doc_path}'}}"

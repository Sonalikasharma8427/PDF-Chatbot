import os
import fitz
import uuid
import shutil
from dotenv import load_dotenv
from pymongo import MongoClient
from sqlalchemy.orm import Session
from langchain_chroma import Chroma
from fastapi.responses import JSONResponse
from langchain_openai import OpenAIEmbeddings
from langchain.text_splitter import RecursiveCharacterTextSplitter
from fastapi import APIRouter, File, UploadFile, Form, Depends, Query,status

from config.db import get_db
from models.models import Documents
from utils.auth import get_current_user
from logger_config.config import setup_logger
from schemas.models import DocumentsBase, DeleteDocuments

# Create a FastAPI router
router = APIRouter()
# Load environment variables
load_dotenv("/home/chatbotuser/Fastapi_imagebot/.env")
#Api key and base location
api_key = os.environ.get("OPENAI_API_KEY")
base_loc = os.environ.get("base_loc")
#Setup mongo db environment variables
MONGO_URL = os.environ.get("MONGO_URL")
DB_NAME = os.environ.get("DB_NAME")
COLLECTION_NAME = os.environ.get("COLLECTION_NAME")

# Setup logger
logger = setup_logger()

def create_doc_directory(chatbot_id):
    try:
        documents_dir = os.path.join(base_loc,chatbot_id,"documents")
        os.makedirs(documents_dir, exist_ok=True)
        return documents_dir
    except Exception as e:
        error_message = f"Failed to create document directory: {str(e)}"
        logger.error(error_message)
        return None

def save_uploaded_file(file,chatbot_id):
    doc_dir = create_doc_directory(chatbot_id)
    file_name = file.filename
    file_path = os.path.join(doc_dir, file_name)
    
    # Check if the file already exists
    if os.path.exists(file_path):
        logger.error(f"File already exists: {file_name}")
        return {
            "success": False,
            "message": f"File '{file_name}' already exists.",
            "doc_dir": doc_dir,
            "file_path": None
        }
    try:
        with open(file_path, "wb") as f:
            f.write(file.file.read())
        logger.info(f"PDF document saved to: {file_path}")
        return {
            "success": True,
            "message": "Document saved successfully.",
            "doc_dir": doc_dir,
            "file_path": file_path
        }
    except Exception as e:
        logger.error(f"Error while saving document: {str(e)}")
        return {
            "success": False,
            "message": "Error while saving document.",
            "doc_dir": doc_dir,
            "file_path": None
        }

def read_pdf(file):
    try:
        with fitz.open(file) as pdf:
            detected_text= []
            metadata = pdf.metadata
            if metadata:
                for key, value in metadata.items():
                    detected_text.append(f"{key}: {value}\n")

            for page_num in range(pdf.page_count):
                page=pdf.load_page(page_num)
                text=page.get_text("text")
                detected_text.append(text+'\n')
        return ''.join(detected_text)
    except Exception as e:
        logger.error(f"Error reading document: {str(e)}")
        return None

def create_embeddings_and_save(file_path,storage_path,book_id,bot_id):
    pdf_text = read_pdf(file_path)
    page_num=0
    try:
        embeddings = OpenAIEmbeddings(api_key=api_key, model="text-embedding-3-small")
        splitter = RecursiveCharacterTextSplitter(
            separators=["\n\n", "\n", " ", ".", ",", ""],
            chunk_size=1000,
            chunk_overlap=200)
        text_chunks = splitter.create_documents([pdf_text])
        for chunk in text_chunks:
            page_num+=1
            chunk.metadata = {
                "chatbot_id": bot_id,
                "book_id": book_id,
                "page_num": page_num,
                "source": os.path.basename(file_path)}

        if not os.path.exists(storage_path):
            os.makedirs(storage_path)

        vector_store = Chroma(
            collection_name=f"chatbot_{bot_id}",
            embedding_function=embeddings,
            persist_directory=storage_path
        )
        vector_store.add_documents(text_chunks)
        return storage_path
    except Exception as e:
        logger.error(f"Error creating embeddings: {str(e)}")
        return None

def save_images_to_mongodb(file_path,chatbot_id):
    client = MongoClient(MONGO_URL)
    db = client[DB_NAME]
    collection = db[COLLECTION_NAME]
    # collection.delete_many({})
    collection.create_index([("file_name", 1), 
                             ("page_number", 1),
                             ("chatbot_id",1),
                             ("image_idx",1),
                             ("image", 1)],
                             unique=True)
    with fitz.open(file_path) as pdf:
        pdf_name = os.path.basename(file_path)

        for page_num in range(pdf.page_count):
            page = pdf[page_num]
            img_list = page.get_images(full=True)
            image_dict = {}
            for image_idx, img in enumerate(img_list, start=1):
                base_image = pdf.extract_image(img[0])
                image_data = base_image["image"]
                image_dict = {
                    "file_name": pdf_name,
                    "page_number": page_num + 1,
                    "image_idx": image_idx,
                    "chatbot_id": chatbot_id,
                    "image": image_data
                }
            try:
                # Use a filter to check for existing records before insertion
                collection.update_one(
                        {"file_name": pdf_name, "page_number": page_num + 1, "image_idx":image_idx, "chatbot_id":chatbot_id},  # Filter
                        {"$setOnInsert": image_dict},  
                        upsert=True
                    )
            except Exception as e:
                logger.error(f"Error saving image to MongoDB: {e}")
    client.close()

@router.post("/FileUpload", response_model= DocumentsBase)
async def upload_document(file: UploadFile = File(...),
                          chatbot_id: int = Form(...),
                          current_user: int = Depends(get_current_user),
                          db: Session = Depends(get_db)):
    try:
        user_id = str(current_user)
        bot_id = str(chatbot_id)
        
        result = save_uploaded_file(file,bot_id)
        if not result["success"]:
            return JSONResponse(
                content={"success":False,"message":result["message"]},
                status_code=status.HTTP_400_BAD_REQUEST
            )
        else:
            saved_file_path = result["file_path"]
            book_id = str(uuid.uuid4())
            storage_path = os.path.join(base_loc,bot_id,"chroma_db")
            chromadb_path = create_embeddings_and_save(saved_file_path,storage_path,book_id,chatbot_id)
            save_images_to_mongodb(saved_file_path,chatbot_id)
            if chromadb_path is not None:
                logger.info("Document uploaded successfully")
                db_document = Documents(
                    doc_id = book_id,
                    chatbot_id = chatbot_id,
                    doc_title = file.filename,
                    doc_path = saved_file_path,
                    chroma_path = chromadb_path
                )
                db.add(db_document)
                db.commit()
                db.refresh(db_document)

                return JSONResponse (
                    content = {"success": True, "message": "Document uploaded successfully"},
                    status_code = status.HTTP_200_OK
                    )
            else:
                if os.path.exists(saved_file_path) or os.path.exists(storage_path):
                    os.remove(saved_file_path)
                    shutil.rmtree(storage_path)
                return JSONResponse(
                    content={"success": False, "message": "Failed to Upload Documents"},
                    status_code=status.HTTP_400_BAD_REQUEST 
                )
    except Exception as e:
        logger.error(f"Error uploading document: {str(e)}") 
        db.rollback()
        return JSONResponse (
            content = {"success": False, "message": "Error uploading document"},
            status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        )   

@router.get("/GetDocuments")
async def get_documents(current_user: int = Depends(get_current_user), 
                        chatbot_id:int = Query(...), 
                        db: Session = Depends(get_db)):
    try:
        documents = db.query(Documents).filter(
            Documents.chatbot_id == chatbot_id
        ).all()
        if documents:
            documents_response = [
                {
                    "doc_id": doc.doc_id,
                    "chatbot_id": doc.chatbot_id,
                    "doc_title": doc.doc_title,
                    "doc_path": doc.doc_path
                }
                for doc in documents
            ]
            return JSONResponse(
                content={"success": True, "documents": documents_response},
                status_code=status.HTTP_200_OK
            )
        else:
            return JSONResponse(
                content={"success": False, "message": "No documents found"},
                status_code= status.HTTP_404_NOT_FOUND
            )
    except Exception as e:
        logger.error(f"Error getting documents: {str(e)}")
        return JSONResponse(
            content={"success": False, "message": "Error getting documents"},
            status_code= status.HTTP_500_INTERNAL_SERVER_ERROR
        )

@router.delete("/DeleteDocument", response_model= DeleteDocuments)
async def delete_document(doc_id: str = Query(...),
                          chatbot_id: int = Query(...), 
                          current_user: int = Depends(get_current_user), 
                          db: Session = Depends(get_db)):
    try:
        document = db.query(Documents).filter(
            Documents.doc_id == doc_id,
            Documents.chatbot_id == chatbot_id
        ).first()
        if document:
            if os.path.exists(document.doc_path):
                os.remove(document.doc_path)
            if os.path.exists(document.chroma_path):
                embedding_function = OpenAIEmbeddings(api_key=api_key, model="text-embedding-3-small")
                chroma_store = Chroma(
                persist_directory=document.chroma_path,
                embedding_function=embedding_function,
                collection_name=f"chatbot_{chatbot_id}"
            )
                result = chroma_store.get(
                    where={'book_id': doc_id},  # Filter to get only embeddings attached to this book
                    # include=['ids', 'embeddings', 'metadatas', 'documents'] # Adjust which fields you want to retrieve
                    include=["embeddings"] # Adjust which fields you want to retrieve"] 
                )
                doc_ids_to_delete = result.get('ids', [])
                chroma_store.delete(doc_ids_to_delete)
                
                # Delete the related image records from MongoDB
                mongo_client = MongoClient(MONGO_URL)
                mongo_db = mongo_client[DB_NAME]
                images_collection = mongo_db[COLLECTION_NAME]
                # Delete based on the file_name (document title) and chatbot_id
                delete_result = images_collection.delete_many({
                    "file_name": document.doc_title,
                    "chatbot_id": chatbot_id
                })
                logger.info(f"Deleted {delete_result.deleted_count} image records from MongoDB for document {document.doc_title}")
                mongo_client.close()

            db.delete(document)
            db.commit()
            return JSONResponse(
                content={"success": True, "message": "Document deleted successfully"},
                status_code= status.HTTP_200_OK
            )
        else:
            return JSONResponse(
                content={"success": False, "message": "Document not found"},
                status_code= status.HTTP_404_NOT_FOUND
            )
    except Exception as e:
        logger.error(f"Error deleting document: {str(e)}")
        db.rollback()
        return JSONResponse(
            content= {"success": False, "message": "Error deleting document"},
            status_code= status.HTTP_500_INTERNAL_SERVER_ERROR
        )   
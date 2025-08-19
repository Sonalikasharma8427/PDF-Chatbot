import os
import fitz
import uuid
import re
import redis
from dotenv import load_dotenv
from pymongo import MongoClient
from sqlalchemy.orm import Session
from langchain_chroma import Chroma
from fastapi.responses import JSONResponse
from motor.motor_asyncio import AsyncIOMotorClient
from langchain.retrievers import EnsembleRetriever
from langchain.chains import create_retrieval_chain
from fastapi import APIRouter, Depends, status, Query
from langchain_community.retrievers import BM25Retriever
from langchain_openai import OpenAIEmbeddings, ChatOpenAI
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain.chains.combine_documents import create_stuff_documents_chain
from langchain.chains.history_aware_retriever import create_history_aware_retriever


from logger_config.config import setup_logger
from config.db import get_db
# from models.models import Chats
from schemas.models import StartChatRequest
from utils.auth import get_current_user

logger = setup_logger()

router = APIRouter()

load_dotenv("/home/chatbotuser/Fastapi_imagebot/.env")
api_key = os.getenv("OPENAI_API_KEY")
base_loc = os.getenv("base_loc")

#Setup mongo db environment variables
MONGO_URL = os.environ.get("MONGO_URL")
MONGO_CLIENT = AsyncIOMotorClient(MONGO_URL)
DB_NAME = os.environ.get("DB_NAME")
DB = MONGO_CLIENT[DB_NAME]
COLLECTION_NAME = os.environ.get("COLLECTION_NAME")
CHAT_COLLECTION_NAME = os.environ.get("CHAT_COLLECTION_NAME")
CHAT_SESSION_COLLECTION = DB[CHAT_COLLECTION_NAME]

retrieval_chain = {}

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
    
def load_vector_store(storage_path,chatbot_id):
    try:
        embeddings = OpenAIEmbeddings(api_key=api_key, model="text-embedding-3-small")
        vector_store = Chroma(collection_name= f"chatbot_{chatbot_id}",persist_directory=storage_path, embedding_function=embeddings)
        return vector_store
    except Exception as e:
        logger.error(f"Error loading vector store: {str(e)}")
        return None

def extract_page_numbers_from_response(response_text):
    # """Extract all page numbers mentioned in the response text."""
    # # Regex captures 'page' followed by numbers, allowing optional 'pages' and commas
    # return [int(num) for num in re.findall(r'page(?:s)?\s*(\d+)\s*(?:-|to)\s*(\d+)', response_text, re.IGNORECASE)]
    page_numbers = []
    
    # Handle single page numbers
    single_pages = re.findall(r'page(?:s)?\s*(\d+)(?!\s*(?:-|to))', response_text, re.IGNORECASE)
    page_numbers.extend([int(num) for num in single_pages])
    
    # Handle page ranges (e.g., "page 5-10")
    page_ranges = re.findall(r'page(?:s)?\s*(\d+)\s*(?:-|to)\s*(\d+)', response_text, re.IGNORECASE)
    for start, end in page_ranges:
        page_numbers.extend(range(int(start), int(end) + 1))
    
    return page_numbers

def get_related_images(page_numbers, file_path):
    client = MongoClient(MONGO_URL)
    db = client[DB_NAME]
    collection = db[COLLECTION_NAME]

    images = []
    processed_pages = set()
    try:
        for file in os.listdir(file_path):
            if file.endswith(".pdf"):
                current_file_path = os.path.join(file_path, file)
                with fitz.open(current_file_path) as pdf:
                    file_name = pdf.name
                    for page_number in page_numbers:
                        if file_name and page_number and (file_name, page_number) not in processed_pages:
                            processed_pages.add((file_name, page_number))
                            image_cursor = collection.find({"file_name": file_name, "page_number": page_number})
                            for image in image_cursor:
                                images.append(image["image"])
    except Exception as e:
        logger.error(f"Error getting related images: {str(e)}")
    
    finally:
        client.close()
    print(images)
    return images

def create_bm25_retriever(file_path):
    if not os.path.exists(file_path):
        logger.error(f"Document path not found: {file_path}")
        return None
    all_docs = [] 
    for file in os.listdir(file_path):
        current_documents_path = os.path.join(file_path, file)
        try:
            pdf_text = read_pdf(current_documents_path)
            splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
            docs = splitter.create_documents([pdf_text])
            all_docs.extend(docs)
        except Exception as e:
            logger.error(f"Error creating bm25 retriever: {str(e)}")
            return None
    if not all_docs:
        logger.error("No documents found")
        return None
    bm25_retriever  = BM25Retriever.from_documents(all_docs)
    bm25_retriever.k = 3
    return bm25_retriever

def create_chain(vector_store, bm25_retriever, chatbot_id):
    if vector_store is None or bm25_retriever is None:
        return ValueError("Error loading vector store or bm25 retriever")
    model = ChatOpenAI(model="gpt-4o-mini", temperature=0.2)
    retriever = vector_store.as_retriever(search_type = "similarity",search_kwargs={"k": 3, "filter": {"chatbot_id": chatbot_id}})
    ensemble_retriever = EnsembleRetriever(retrievers=[bm25_retriever, retriever], weights=[0.3, 0.7])

    contextualize_que_system_prompt = """ 
        Given the chat history and the latest user question, refine the query for clarity and completeness:
        1. If the query references earlier conversation (e.g., "Previous question or answer"), rephrase it into a clear, standalone question with relevant context.
        2. If the query is complex, break it into concise, logically ordered sub-queries while preserving the original meaning.
        3. If the query is already clear, return it as is.
        4. Ensure each sub-query is self-contained and addresses distinct aspects of the original query.
            Do not provide answers. Focus only on refining the query.
        """

    retriever_prompt = ChatPromptTemplate.from_messages([
        ("system", contextualize_que_system_prompt),
        MessagesPlaceholder("chat_history"),
        ("human", "{input}")])

    history_aware_retriever = create_history_aware_retriever(llm=model, retriever=ensemble_retriever, prompt=retriever_prompt)
    
    qa_system_prompt = """
    You are an AI assistant answering questions strictly based on the provided document context.

    Guidelines:
    1. For greetings (e.g., "hello," "hi") or small talk, respond politely without referencing the document.
    2. For all other queries:
    - Use **all relevant context from the document only** provided. If the answer isn't directly available, attempt to infer from related information.
    - If only partial information is found or not fully answer is there, **state that and provide what’s available** and **return whats similar user query**.
    - For document summaries:
        - Use the **Table of Contents (TOC)** if available.
        - Otherwise, summarize the **first page**.
    - Address **each sub-query separately**.
    - Provide answers with *detailed*as much context similarity as possible**.
    - If the answer is found **Always Provide page numbers from which answer came**.
    3. If the document does not cover the query, respond with:
    "Sorry, I cannot provide information on that topic based on the current document."

    Ensure answers are **friendly, detailed, and easy to understand**.

    <context>
    {context}
    </context>
    """

    prompt = ChatPromptTemplate.from_messages([
        ("system", qa_system_prompt),
        MessagesPlaceholder("chat_history"),
        ("human", "{input}")])

    chain = create_stuff_documents_chain(llm=model, prompt=prompt)
    retriever_chain = create_retrieval_chain(history_aware_retriever, chain)
    return retriever_chain


def process_chat(chain, question, chat_history,file_path):
    all_related_images = []

    response = chain.invoke({"chat_history": chat_history[-10:], "input": question})
    page_numbers = extract_page_numbers_from_response(response["answer"])
    print(">>>>>>>>>>>>>",page_numbers)
    related_images = get_related_images(page_numbers, file_path)
    response_ = response["answer"]
    
    all_related_images.append(related_images)
    return response_, all_related_images

def create_message(role: str, content: str, related_images: list = None):
    return {
        "role": role,  # "human" or "ai"
        "content": content,
        "related_images": related_images or []  # store image URLs or paths
    }

# Start chat api
@router.post("/Startchat")
async def start_chat(request: StartChatRequest,
                     current_user: int = Depends(get_current_user),
                     db:Session = Depends(get_db)
                     ):
    
    try:
        # user_id = str(current_user)
        chatbot_id = request.chatbot_id
        bot_id = str(chatbot_id)
        # doc_id = request.doc_id
        question = request.question
        chat_id = request.chat_id

        if not chat_id:
            chat_id = str(uuid.uuid4())
            print("Chat id: ", chat_id)
            session_id = f"{bot_id}_{chat_id}"
            print("Session id: ", session_id)
            storage_path = os.path.join(base_loc,bot_id,"chroma_db")
            print(">>>>>",storage_path)
            if not os.path.exists(storage_path):
                return JSONResponse(
                    content = {"message": "Document not found"},
                    status_code = status.HTTP_404_NOT_FOUND
                )
            if  chatbot_id not in retrieval_chain:
                print("Chain not found")
                try:
                    vector_store = load_vector_store(
                        storage_path=storage_path,
                        chatbot_id= chatbot_id
                    )
                    documents_path = os.path.join(base_loc,bot_id,"documents")
                    bm25_retriever = create_bm25_retriever(documents_path)
                    chain = create_chain(vector_store, bm25_retriever, chatbot_id)
                    retrieval_chain[chatbot_id] = chain
                    print("Chain created")
                except Exception as e:
                    logger.error(f"Error creating chain: {str(e)}")
                    return JSONResponse(
                        content = {"message": f"Error initializing chain: {str(e)}"},
                        status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
                    )
            
            else:
                print("Existing Chain found")
                chain = retrieval_chain[chatbot_id]
            documents_path = os.path.join(base_loc,bot_id,"documents")
            
            chat_history = []
            answer, related_images = process_chat(
                chain=chain,
                question=request.question,
                chat_history=chat_history,
                file_path = documents_path
            )
            human_message = create_message("human", question)
            ai_message = create_message("ai", answer, related_images)
            chat_history.extend([human_message, ai_message])
            # Save session details
            session_data = {
                "session_id": session_id,
                "chatbot_id": chatbot_id,
                "chat_history": chat_history
            }
            
            # Insert new session
            await CHAT_SESSION_COLLECTION.insert_one(session_data)
            # chat_data = Chats(
            #     chat_id = chat_id,
            #     chatbot_id = chatbot_id
            # # )
            # db.add(chat_data)
            # db.commit()
            # db.refresh(chat_data)
            return JSONResponse (
                content = {
                "chat_id":chat_id,
                "answer":answer,
                "related_images":related_images if related_images else [],
                "chat_history":chat_history
            },status_code=status.HTTP_200_OK
            )

        else:
            print("Existing Session Found")
            session_id = f"{bot_id}_{chat_id}"
            storage_path = os.path.join(base_loc,bot_id,"chroma_db")
            session = await CHAT_SESSION_COLLECTION.find_one({"session_id": session_id})
            if not session:
                return JSONResponse(
                    content={"message": "Chat session not found"},
                    status_code=status.HTTP_404_NOT_FOUND
                )
            chat_history = session.get("chat_history", [])
            if chatbot_id not in retrieval_chain:
                try:
                    vector_store = load_vector_store(
                        storage_path=storage_path,
                        chatbot_id= chatbot_id
                    )
                    documents_path = os.path.join(base_loc,bot_id,"documents")
                    bm25_retriever = create_bm25_retriever(documents_path)
                    chain = create_chain(vector_store, bm25_retriever, chatbot_id)
                    retrieval_chain[chatbot_id] = chain
                except Exception as e:
                    logger.error(f"Error creating chain: {str(e)}")
                    return JSONResponse(
                        content = {"message": f"Error initializing chain: {str(e)}"},
                        status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
                    )
            else:
                chain = retrieval_chain[chatbot_id]

            documents_path = os.path.join(base_loc, bot_id, "documents")
            # Process the new question within the existing chat session
            answer, related_images = process_chat(
                chain=chain,
                question=question,
                chat_history=chat_history,
                file_path = documents_path
                
            )
            human_message = create_message("human", question)
            ai_message = create_message("ai", answer, related_images)
            chat_history.extend([human_message, ai_message])

            await CHAT_SESSION_COLLECTION.update_one(
                {"session_id": session_id},
                {"$set": {"chat_history": chat_history
            }}
            )

            # chat_data = Chats(
            #     chat_id = chat_id,
            #     chatbot_id = chatbot_id
            # )
            # db.add(chat_data)
            # db.commit()
            # db.refresh(chat_data)

            return JSONResponse(
                content={
                "chat_id":chat_id,
                "answer":answer,
                "related_images":related_images if related_images else [],
                "chat_history":chat_history
            },status_code=status.HTTP_200_OK
            )
        
    except Exception as e:
        logger.error(f"Error in start chat endpoint: {str(e)}")
        #if any error occur
        db.rollback()
        raise JSONResponse(
            content={"message": f"Internal server error {str(e)}"},
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

# Get chat history api
@router.get("/GetChatHistory")
async def get_chat_history(chat_id: str = Query(...), 
                           current_user: int = Depends(get_current_user),
                           chatbot_id: int = Query(...)):
    try:
        session_id = f"{chatbot_id}_{chat_id}"
        session = await CHAT_SESSION_COLLECTION.find_one({"session_id": session_id})
        if not session:
            return JSONResponse(
                content={"message": "Chat session not found"},
                status_code=status.HTTP_404_NOT_FOUND
            )
        chat_history = session.get("chat_history", [])
        return JSONResponse(
            content={"chat_history": chat_history},
            status_code=status.HTTP_200_OK
        )
    except Exception as e:
        logger.error(f"Error in get chat history endpoint: {str(e)}")
        return JSONResponse(
            content={"message": f"Internal server error {str(e)}"},
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR
        )

#delete chat history api
@router.delete("/DeleteChatHistory")
async def delete_chat_history(chat_id: str = Query(...), 
                              current_user: int = Depends(get_current_user),
                              chatbot_id: int = Query(...)):
    try:
        session_id = f"{chatbot_id}_{chat_id}"
        session = await CHAT_SESSION_COLLECTION.find_one({"session_id": session_id})
        if not session:
            return JSONResponse(
                content={"message": "Chat session not found"},
                status_code=status.HTTP_404_NOT_FOUND
            )
        await CHAT_SESSION_COLLECTION.delete_one({"session_id": session_id})
        return JSONResponse(
            content={"message": "Chat session deleted successfully"},
            status_code=status.HTTP_200_OK
        )
    except Exception as e:
        logger.error(f"Error in delete chat history endpoint: {str(e)}")
        return JSONResponse(
            content={"message": f"Internal server error {str(e)}"},
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
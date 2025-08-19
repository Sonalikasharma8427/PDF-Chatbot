import jwt
from requests import request
from fastapi.security import OAuth2PasswordBearer
from dotenv import load_dotenv
import uvicorn
import os
import datetime
from jwt.exceptions import ExpiredSignatureError
from fastapi import FastAPI, HTTPException, Depends, status

load_dotenv("/home/chatbotuser/Fastapi_imagebot/.env")

app = FastAPI()
#Django secret key
DJANGO_SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")

# Set up OAuth2 with Bearer Token
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

async def get_current_user(token: str = Depends(oauth2_scheme)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"Authenticate": "Bearer"},
    )
    expired_token_exception = HTTPException(  # Define this variable
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token has expired",
        headers={"Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, DJANGO_SECRET_KEY, algorithms=["HS256"])
        print(payload)
        user_id = payload.get("user_id")
        print(user_id)
        if user_id is None:
            raise credentials_exception
        return user_id
    except ExpiredSignatureError:
        # Handle expired tokens specifically
        raise expired_token_exception

    except jwt.PyJWTError:
        raise credentials_exception

@app.get("/test-auth")
async def test_auth(current_user: int = Depends(get_current_user)):     
    return {"message": "Authentication successful!", "user_id": current_user}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)


# import os
# from dotenv import load_dotenv
# from langchain_chroma import Chroma
# from langchain_openai import OpenAIEmbeddings

# load_dotenv("/home/chatbotuser/Fastapi_imagebot/.env")
# api_key = os.getenv("OPENAI_API_KEY")
# base_loc = os.getenv("base_loc")

# #Setup mongo db environment variables
# MONGO_URL = os.environ.get("MONGO_URL")
# DB_NAME = os.environ.get("DB_NAME")
# COLLECTION_NAME = os.environ.get("COLLECTION_NAME")
# CHAT_COLLECTION_NAME = os.environ.get("CHAT_COLLECTION_NAME")

# user_id ="2"
# chatbot_id = "1"
# book_id = "232423cf-2412-40fb-b941-88e98aadee78"
# storage_path = os.path.join(base_loc, "2", "1", "chroma_db")


# def load_vector_store(storage_path,chatbot_id):
#     embeddings = OpenAIEmbeddings(api_key=api_key, model="text-embedding-3-small")
#     vector_store = Chroma(collection_name= f"chatbot_{chatbot_id}",persist_directory=storage_path, embedding_function=embeddings)
#     return vector_store


# if __name__ == "__main__":
#     vector_store = load_vector_store(storage_path, chatbot_id)
    
#     result = vector_store.get(
#         where={'book_id': book_id},  # Filter to get only embeddings attached to this book
#         # include=['ids', 'embeddings', 'metadatas', 'documents'] # Adjust which fields you want to retrieve
#         include=["documents"] # Adjust which fields you want to retrieve"] 
#     )
#     print(result)
#     print(len(result))

#     doc_ids_to_delete = result.get('ids', [])
#     print(doc_ids_to_delete)
#     # print(len(doc_ids_to_delete))

    # vector_store.delete(doc_ids_to_delete)
    # result = vector_store.get(
    #     where={'book_id': book_id},  # Filter to get only embeddings attached to this book
    #     # include=['ids', 'embeddings', 'metadatas', 'documents'] # Adjust which fields you want to retrieve
    #     include=["embeddings"] # Adjust which fields you want to retrieve"] 
    # )
    # print(result)
    # print(doc_ids_to_delete)

    
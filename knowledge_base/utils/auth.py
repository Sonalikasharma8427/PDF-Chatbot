import os
import jwt
from dotenv import load_dotenv
from jwt.exceptions import ExpiredSignatureError
from fastapi.security import OAuth2PasswordBearer
from fastapi import  Depends, status, HTTPException

from logger_config.config import setup_logger

logger = setup_logger()

load_dotenv("/home/chatbotuser/Fastapi_imagebot/.env")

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
        user_id = payload.get("user_id")
        # chatbot_id = payload.get("chatbot_id")
        if user_id is None:
            raise credentials_exception
        return user_id
    except ExpiredSignatureError:
        # Handle expired tokens specifically
        raise expired_token_exception

    except jwt.PyJWTError:
        raise credentials_exception


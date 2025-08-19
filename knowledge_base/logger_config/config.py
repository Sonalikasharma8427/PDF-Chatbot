import logging,os
from logging.handlers import TimedRotatingFileHandler


# Global flag to track initialization
_logger_initialized = False

def setup_logger():
    global _logger_initialized
    
    # Create a logger
    logger = logging.getLogger("KnowledgeBase")
    if not _logger_initialized:
        logger.setLevel(logging.DEBUG)
        logger.propagate = False
        # Clear any existing handlers to prevent duplication
        if logger.hasHandlers():
            logger.handlers.clear()
        
        log_file_path = "/home/chatbotuser/chatbot-platform/Logs/info.log"
        # Create a formatter
        formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')

        # Create a console handler and set level to ERROR
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.DEBUG)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

        file_handler = TimedRotatingFileHandler(log_file_path,when='midnight',interval=1,backupCount=10)
        file_handler.setLevel(logging.INFO)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
        _logger_initialized = True

    return logger


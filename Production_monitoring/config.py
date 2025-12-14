import os
from dotenv import load_dotenv

load_dotenv()  # загружаем .env

DEVELOPER_USERNAME = os.getenv("DEVELOPER_USERNAME")
DEVELOPER_PASSWORD = os.getenv("DEVELOPER_PASSWORD")

import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
ESP32_IP = os.getenv("ESP32_IP")
ADMIN_USER_ID = int(os.getenv("ADMIN_USER_ID", 0))
WEBSITE_API_KEY = os.getenv("WEBSITE_API_KEY")

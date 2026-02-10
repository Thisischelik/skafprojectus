import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv('BOT_TOKEN')
ESP32_IP = os.getenv('ESP32_IP', '')
ADMIN_USER_ID = int(os.getenv('ADMIN_USER_ID', '0'))

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN не найден в .env файле!")

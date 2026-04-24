import logging
import requests
import asyncio
from datetime import datetime, timedelta
from telegram import Update, ReplyKeyboardMarkup, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler
from database import LockerDatabase
from config import BOT_TOKEN, ESP32_IP, ADMIN_USER_ID

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO # Возвращаем INFO, чтобы видеть запуск
)
logger = logging.getLogger(__name__)

# Оставляем тихими только вспомогательные библиотеки
logging.getLogger('apscheduler').setLevel(logging.WARNING)
logging.getLogger('httpx').setLevel(logging.WARNING)

print("🚀 ЗАПУСК БОТА...")

db = LockerDatabase()
print("📁 База данных подключена")

class ESP32Client:
    def __init__(self, base_ip=ESP32_IP):
        self.base_ip = base_ip
    
    def check_online(self, locker_number):
        try:
            if locker_number == 1 and self.base_ip:
                response = requests.get(f"http://{self.base_ip}/api/data", timeout=5)
                return response.status_code == 200
            else:
                return True
        except:
            return False
    
    def open_locker(self, locker_number):
        try:
            if locker_number == 1 and self.base_ip:
                response = requests.get(f"http://{self.base_ip}/open", timeout=10)
                return response.status_code == 200, "Шкафчик открыт"
            else:
                return True, f"✅ Шкафчик #{locker_number} открыт (демо)"
        except Exception as e:
            if locker_number == 1:
                return False, f"Ошибка ESP32: {str(e)}"
            else:
                return True, f"✅ Шкафчик #{locker_number} открыт (демо)"
    
    def close_locker(self, locker_number):
        try:
            if locker_number == 1 and self.base_ip:
                response = requests.get(f"http://{self.base_ip}/close", timeout=10)
                return response.status_code == 200, "Шкафчик закрыт"
            else:
                return True, f"✅ Шкафчик #{locker_number} закрыт (демо)"
        except Exception as e:
            if locker_number == 1:
                return False, f"Ошибка ESP32: {str(e)}"
            else:
                return True, f"✅ Шкафчик #{locker_number} закрыт (демо)"

esp32 = ESP32Client()
app_instance = None

async def poll_esp32_data(context: ContextTypes.DEFAULT_TYPE):
    if not ESP32_IP:
        return
        
    try:
        # 1. Запрашиваем данные
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Опрос ESP32 ({ESP32_IP})...") # Убрал \r для чистоты логов
        response = requests.get(f"http://{ESP32_IP}/api/data", timeout=5) # Увеличил таймаут
        
        if response.status_code == 200:
            data = response.json()
            print(f"    ├─ Ответ от ESP32: {data}") # ПРОВЕРКА JSON
            
            # Извлекаем ID из ЛЮБОГО ключа (у тебя в bot.ino сейчас 'last_card')
            last_card = data.get("uid") or data.get("last_card")
            locker_status = data.get("status")
            
            if last_card and str(last_card) != "None" and len(str(last_card)) > 2:
                print(f"    └─ >>> КАРТА ДЛЯ ТЕСТА: {last_card}")
                
                # Пытаемся сбросить ESP32
                try: requests.get(f"http://{ESP32_IP}/api/data?clear=1", timeout=1)
                except: pass

                # 1. СНАЧАЛА ПРОВЕРЯЕМ РЕЖИМ РЕГИСТРАЦИИ (любая активная сессия)
                try:
                    cursor = db.conn.cursor()
                    now = datetime.now()
                    cursor.execute('''
                        SELECT id, user_id, locker_number FROM card_registration_sessions 
                        WHERE expires_at > ? 
                        ORDER BY created_at DESC LIMIT 1
                    ''', (now,))
                    reg_session = cursor.fetchone()
                except:
                    reg_session = None

                if reg_session:
                    session_id, user_id, locker_num = reg_session
                    print(f"    ├─ РЕЖИМ РЕГИСТРАЦИИ: Сессия найдена (User:{user_id}, Шкаф:{locker_num})")
                    
                    # Ищем активную аренду для привязки
                    cursor.execute("SELECT id FROM rentals WHERE user_id = ? AND status = 'active' LIMIT 1", (user_id,))
                    rental_row = cursor.fetchone()
                    rental_id = rental_row[0] if rental_row else None
                    
                    try:
                        # Проверяем, нет ли уже этой карты
                        cursor.execute("SELECT card_uid FROM rfid_cards WHERE card_uid = ?", (last_card,))
                        if cursor.fetchone():
                            print(f"    └─ КАРТА УЖЕ В БАЗЕ. Пропускаю регистрацию.")
                            await notify_user(user_id, f"⚠️ Карта `{last_card}` уже была зарегистрирована ранее.")
                        else:
                            # Добавляем карту
                            cursor.execute('''
                                INSERT INTO rfid_cards (card_uid, user_id, locker_number, rental_id, is_active)
                                VALUES (?, ?, ?, ?, 1)
                            ''', (last_card, user_id, locker_num, rental_id))
                            db.conn.commit()
                            db.delete_card_registration_session(session_id)
                            print(f"    └─ УСПЕХ: Карта {last_card} привязана к пользователю {user_id}")
                            await notify_user(user_id, f"✅ Карта `{last_card}` успешно привязана к шкафчику #{locker_num}!")
                    except Exception as e:
                        print(f"    └─ ОШИБКА регистрации БД: {e}")

                else:
                    # 2. ЕСЛИ НЕ РЕГИСТРАЦИЯ - ПРОВЕРЯЕМ ДОСТУП
                    print(f"    ├─ Проверка доступа для карты {last_card}...")
                    
                    # Получаем данные о карте и владельце одним запросом
                    cursor = db.conn.cursor()
                    cursor.execute('''
                        SELECT rc.user_id, rc.locker_number, rc.rental_id, r.status as rental_status
                        FROM rfid_cards rc
                        LEFT JOIN rentals r ON rc.rental_id = r.id
                        WHERE rc.card_uid = ? AND rc.is_active = 1
                    ''', (last_card,))
                    card_data = cursor.fetchone()

                    if card_data:
                        user_id, locker_number, rental_id, rental_status = card_data
                        print(f"    ├─ Владелец: {user_id}, Шкаф: #{locker_number}, Статус аренды: {rental_status}")
                        
                        if rental_status == 'active':
                            # Выполняем действие
                            if locker_status == "closed":
                                print(f"    └─ КОМАНДА: ОТКРЫТЬ Шкаф #{locker_number}")
                                esp32.open_locker(locker_number)
                                db.log_access(rental_id, "rfid")
                                await notify_user(user_id, f"🔓 Шкафчик #{locker_number} открыт картой")
                            else:
                                print(f"    └─ КОМАНДА: ЗАКРЫТЬ Шкаф #{locker_number}")
                                esp32.close_locker(locker_number)
                                await notify_user(user_id, f"🔒 Шкафчик #{locker_number} закрыт картой")
                        else:
                            print(f"    └─ ДОСТУП ЗАПРЕЩЕН: Аренда не активна (статус: {rental_status})")
                            await notify_user(user_id, f"❌ Карта считана, но ваша аренда #{rental_id} не активна.")
                    else:
                        print(f"    └─ КАРТА НЕИЗВЕСТНА: {last_card}")
        
    except Exception as e:
        # print(f"DEBUG Error: {e}") 
        pass
                        
    except Exception as e:
        pass

async def notify_user(user_id, message):
    try:
        if app_instance:
            await app_instance.bot.send_message(chat_id=user_id, text=message, parse_mode='Markdown')
            logger.info(f"Уведомление отправлено пользователю {user_id}")
    except Exception as e:
        logger.error(f"Ошибка отправки уведомления пользователю {user_id}: {e}")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    personal_id = db.add_user(user.id, user.username, user.first_name)
    
    keyboard = [
        ["🗄️ Арендовать шкафчик"],
        ["📊 Моя аренда", "🔑 Мои карты NFC"],
        ["🔓 Открыть шкафчик", "🔒 Закрыть шкафчик"],
        ["🏁 Завершить аренду", "📞 Поддержка"]
    ]
    
    if user.id == ADMIN_USER_ID:
        keyboard.append(["🛠️ Админ панель", "🌐 Веб-сайт"])
    
    welcome_text = f"""
👋 Привет, {user.first_name}!

🆔 Твой персональный ID: `{personal_id}`
🤖 Я бот для управления умными шкафчиками.

🗄️ Доступные шкафчики:
• #1 - 🟢 Реальный шкаф (ESP32 + NFC)
• #2-5 - 🟡 Демо-шкафчики

💡 Правило: один аккаунт = один шкафчик
🔑 NFC: можно добавить виртуальную карту для демо-шкафов
    """
    
    await update.message.reply_text(
        welcome_text,
        reply_markup=ReplyKeyboardMarkup(keyboard, resize_keyboard=True),
        parse_mode='Markdown'
    )

async def rent_locker(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    active_rental = db.get_active_rental(user_id)
    
    if active_rental:
        locker_number = active_rental[3]
        time_left = active_rental[6] - datetime.now()
        hours_left = max(0, int(time_left.total_seconds() // 3600))
        
        await update.message.reply_text(
            f"❌ У вас уже есть активная аренда!\n"
            f"🗄️ Шкафчик: #{locker_number}\n"
            f"⏰ Осталось: {hours_left} часов"
        )
        return
    
    await show_available_lockers(update, context)

async def show_available_lockers(update: Update, context: ContextTypes.DEFAULT_TYPE):
    available_lockers = db.get_available_lockers()
    
    if not available_lockers:
        await update.message.reply_text("😔 Все шкафчики заняты. Попробуйте позже.")
        return
    
    keyboard = []
    for locker in available_lockers:
        locker_number = locker['locker_number']
        
        if locker_number == 1:
            is_online = esp32.check_online(locker_number)
            status_icon = "🟢" if is_online else "🔴"
            button_text = f"🗄️ Шкафчик #{locker_number} - {status_icon} Реальный (NFC)"
        else:
            button_text = f"🗄️ Шкафчик #{locker_number} - 🟡 Демо (виртуальная карта)"
        
        keyboard.append([InlineKeyboardButton(button_text, callback_data=f"rent_{locker_number}")])
    
    keyboard.append([InlineKeyboardButton("❌ Отмена", callback_data="cancel")])
    
    await update.message.reply_text(
        "🎯 Выберите шкафчик для аренды:\n\n"
        "🟢 Реальный - требуется физическая NFC карта\n"
        "🟡 Демо - можно добавить виртуальную карту",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def handle_locker_selection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    
    if query.data == "cancel":
        await query.edit_message_text("❌ Выбор шкафчика отменен")
        return
    
    if query.data.startswith("rent_"):
        locker_number = int(query.data.split("_")[1])
        
        if locker_number == 1:
            if not esp32.check_online(locker_number):
                await query.edit_message_text("❌ Шкафчик #1 сейчас офлайн и недоступен для аренды.")
                return
        
        try:
            rental_id = db.rent_locker(user_id, locker_number, hours=24)
            personal_id = db.get_user_info(user_id)['personal_id']
            locker_type = "🟢 Реальный" if locker_number == 1 else "🟡 Демо"
            
            if locker_number > 1:
                try:
                    demo_card = db.generate_demo_card(user_id, locker_number, rental_id)
                    card_info = f"\n🔑 Виртуальная карта создана автоматически!\nID карты: `{demo_card}`"
                except Exception as e:
                    card_info = f"\n⚠️ Не удалось создать карту: {str(e)}"
            else:
                card_info = "\n\n📱 Для доступа приложите физическую NFC карту к считывателю"
            
            success_text = f"""
✅ Вы арендовали шкафчик!

🗄️ Номер: #{locker_number}
📋 Тип: {locker_type}
🆔 Ваш ID: `{personal_id}`
📅 Аренда: 24 часа
🕐 До: {(datetime.now() + timedelta(hours=24)).strftime('%d.%m.%Y %H:%M')}
{card_info}

💡 Используйте кнопки для управления шкафчиком
            """
            
            await query.edit_message_text(success_text, parse_mode='Markdown')
            
        except Exception as e:
            await query.edit_message_text(f"❌ Не удалось арендовать шкафчик: {str(e)}")

async def open_locker_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    rental = db.get_active_rental(user_id)
    
    if not rental:
        await update.message.reply_text("❌ Нет активной аренды!")
        return
    
    locker_number = rental[3]
    
    if datetime.now() > rental[6]:
        db.complete_rental(rental[0])
        await update.message.reply_text("⏰ Время аренды истекло!")
        return
    
    await update.message.reply_text(f"🔄 Открываю шкафчик #{locker_number}...")
    
    success, message = esp32.open_locker(locker_number)
    
    if success:
        db.log_access(rental[0], "telegram")
        await update.message.reply_text(f"🔓 {message}")
    else:
        await update.message.reply_text(f"❌ Ошибка: {message}")

async def close_locker_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    rental = db.get_active_rental(user_id)
    
    if not rental:
        await update.message.reply_text("❌ Нет активной аренды!")
        return
    
    locker_number = rental[3]
    
    await update.message.reply_text(f"🔄 Закрываю шкафчик #{locker_number}...")
    success, message = esp32.close_locker(locker_number)
    
    if success:
        await update.message.reply_text(f"🔒 {message}")
    else:
        await update.message.reply_text(f"❌ Ошибка: {message}")

async def check_rental_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user_info = db.get_user_info(user_id)
    rental = db.get_active_rental(user_id)
    
    if rental:
        locker_number = rental[3]
        time_left = rental[6] - datetime.now()
        hours_left = max(0, int(time_left.total_seconds() // 3600))
        minutes_left = max(0, int((time_left.total_seconds() % 3600) // 60))
        locker_type = "🟢 Реальный" if locker_number == 1 else "🟡 Демо"
        
        cards = db.get_user_cards(user_id)
        card_count = len(cards)
        
        status_text = f"""
📦 Ваша активная аренда:

🆔 ID: `{user_info['personal_id']}`
🗄️ Шкафчик: #{locker_number}
📋 Тип: {locker_type}
⏰ Осталось: {hours_left}ч {minutes_left}м
🔑 Карт NFC: {card_count}
🕐 До: {rental[6].strftime('%d.%m.%Y %H:%M')}
        """
        
        if card_count > 0:
            status_text += "\n\n📇 Ваши карты:"
            for card in cards:
                card_preview = card['card_uid'][:20] + "..." if len(card['card_uid']) > 20 else card['card_uid']
                status_text += f"\n• `{card_preview}`"
        
        await update.message.reply_text(status_text, parse_mode='Markdown')
    else:
        await update.message.reply_text(
            f"ℹ️ Нет активной аренды.\n🆔 Ваш ID: `{user_info['personal_id']}`",
            parse_mode='Markdown'
        )

async def show_my_cards(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    rental = db.get_active_rental(user_id)
    
    if not rental:
        await update.message.reply_text("❌ Нет активной аренды!")
        return
    
    locker_number = rental[3]
    cards = db.get_user_cards(user_id)
    
    if not cards:
        if locker_number > 1:
            keyboard = [
                [InlineKeyboardButton("➕ Добавить виртуальную карту", callback_data=f"add_demo_card_{rental[0]}")],
                [InlineKeyboardButton("❌ Отмена", callback_data="cancel_cards")]
            ]
            await update.message.reply_text(
                "🔑 У вас нет привязанных карт NFC.\n\n"
                "💡 Для демо-шкафов можно добавить виртуальную карту!",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        else:
            keyboard = [
                [InlineKeyboardButton("➕ Добавить NFC карту", callback_data=f"add_real_card_{locker_number}")],
                [InlineKeyboardButton("❌ Отмена", callback_data="cancel_cards")]
            ]
            await update.message.reply_text(
                "🔑 У вас нет привязанных карт NFC.\n\n"
                "📱 Вы можете добавить физическую карту, нажав кнопку ниже.",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        return
    
    cards_text = f"🔑 Ваши карты NFC (Шкаф #{locker_number}):\n\n"
    keyboard = []
    
    for i, card in enumerate(cards, 1):
        card_type = "🟡 Виртуальная" if card['card_uid'].startswith("DEMO_") else "🟢 Физическая"
        card_preview = card['card_uid'][:30] + "..." if len(card['card_uid']) > 30 else card['card_uid']
        
        cards_text += f"{i}. {card_type}\n"
        cards_text += f"   ID: `{card_preview}`\n"
        cards_text += f"   📅 Зарегистрирована: {card['registered_at']}\n"
        
        if card['card_uid'].startswith("DEMO_") or locker_number == 1:
            keyboard.append([
                InlineKeyboardButton(
                    f"🗑️ Удалить карту #{i}", 
                    callback_data=f"delete_card_{card['card_uid']}"
                )
            ])
        
        cards_text += "—" * 20 + "\n"
    
    if locker_number > 1:
        keyboard.append([
            InlineKeyboardButton("➕ Добавить ещё карту", callback_data=f"add_demo_card_{rental[0]}")
        ])
    else:
        keyboard.append([
            InlineKeyboardButton("➕ Добавить NFC карту", callback_data=f"add_real_card_{locker_number}")
        ])
    
    await update.message.reply_text(
        cards_text, 
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup(keyboard) if keyboard else None
    )

async def handle_card_actions(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    
    if query.data.startswith("add_real_card_"):
        locker_number = int(query.data.split("_")[3])
        db.create_card_registration_session(user_id, locker_number, duration_seconds=60)
        
        await query.edit_message_text(
            f"⏳ **Режим добавления карты активирован!**\n\n"
            f"У вас есть **60 секунд**, чтобы приложить новую NFC карту к считывателю шкафчика #{locker_number}.\n\n"
            f"Как только карта будет считана, она автоматически привяжется к вашему аккаунту.",
            parse_mode='Markdown'
        )
        return

    if query.data.startswith("add_demo_card_"):
        rental_id = int(query.data.split("_")[3])
        rental = db.get_rental_by_id(rental_id)
        if not rental:
            await query.edit_message_text("❌ Аренда не найдена!")
            return
        
        try:
            demo_card = db.generate_demo_card(user_id, rental[3], rental_id)
            await query.edit_message_text(
                f"✅ Виртуальная карта добавлена!\n\n"
                f"🔑 ID карты: `{demo_card}`\n"
                f"🗄️ Шкаф: #{rental[3]}\n\n"
                f"💡 Теперь вы можете использовать эту карту для доступа",
                parse_mode='Markdown'
            )
        except Exception as e:
            await query.edit_message_text(f"❌ Ошибка создания карты: {str(e)}")
    
    elif query.data.startswith("delete_card_"):
        card_uid = query.data.replace("delete_card_", "")
        try:
            if db.delete_rfid_card(card_uid):
                await query.edit_message_text("✅ Карта удалена!")
            else:
                await query.edit_message_text("❌ Карта не найдена!")
        except Exception as e:
            await query.edit_message_text(f"❌ Ошибка удаления: {str(e)}")
    
    elif query.data == "cancel_cards":
        await query.edit_message_text("❌ Действие отменено")

async def end_rental(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    rental = db.get_active_rental(user_id)
    
    if not rental:
        await update.message.reply_text("❌ Нет активной аренды!")
        return
    
    locker_number = rental[3]
    rental_id = rental[0]
    
    await update.message.reply_text(f"🔄 Завершаю аренду шкафчика #{locker_number}...")
    
    if locker_number == 1:
        esp32.close_locker(locker_number)
    
    db.complete_rental(rental_id)
    duration = datetime.now() - rental[5]
    hours_used = int(duration.total_seconds() // 3600)
    
    summary_text = f"""
🏁 Аренда завершена!

🗄️ Шкафчик: #{locker_number}
📊 Статистика:
⏱️ Время: {hours_used} часов
✅ Все карты NFC отвязаны
    """
    await update.message.reply_text(summary_text)

async def support_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    context.user_data['awaiting_support'] = True
    tickets = db.get_user_tickets(user_id)
    keyboard = [[InlineKeyboardButton("➕ Создать новое обращение", callback_data="create_ticket")]]
    
    if tickets:
        for ticket in tickets[:5]:
            status_icon = "🟢" if ticket['status'] == 'open' else "✅"
            btn_text = f"{status_icon} {ticket['subject']} (#{ticket['id']})"
            keyboard.append([InlineKeyboardButton(btn_text, callback_data=f"open_ticket_{ticket['id']}")])
    
    await update.message.reply_text(
        "📞 Служба поддержки\n\nВыберите тему обращения или создайте новую:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    await update.message.reply_text(
        "Для выхода нажмите кнопку ниже:",
        reply_markup=ReplyKeyboardMarkup([["🏠 Главное меню"]], resize_keyboard=True)
    )

async def handle_text_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    text = update.message.text
    
    if text == "🏠 Главное меню":
        context.user_data.clear()
        await start(update, context)
        return

    if user_id == ADMIN_USER_ID and context.user_data.get('admin_reply_ticket_id'):
        ticket_id = context.user_data['admin_reply_ticket_id']
        if text == "/cancel":
            del context.user_data['admin_reply_ticket_id']
            await update.message.reply_text("❌ Ответ отменен")
            return
        ticket = db.get_ticket(ticket_id)
        db.add_ticket_message(ticket_id, user_id, 'admin', text)
        await notify_user(ticket['user_id'], f"👮‍♂️ Ответ поддержки (Обращение #{ticket_id}):\n{text}")
        await update.message.reply_text(f"✅ Ответ отправлен.")
        del context.user_data['admin_reply_ticket_id']
        return
    
    if context.user_data.get('awaiting_support'):
        if context.user_data.get('creating_ticket'):
            ticket_id = db.create_ticket(user_id, text)
            context.user_data['active_ticket_id'] = ticket_id
            context.user_data['creating_ticket'] = False
            await update.message.reply_text(f"✅ Обращение #{ticket_id} создано!\n\nТеперь опишите проблему подробнее:")
            return
            
        active_ticket_id = context.user_data.get('active_ticket_id')
        if active_ticket_id:
            db.add_ticket_message(active_ticket_id, user_id, 'user', text)
            await update.message.reply_text("✅ Сообщение отправлено")
            return

    if text == "🗄️ Арендовать шкафчик": await rent_locker(update, context)
    elif text == "📊 Моя аренда": await check_rental_status(update, context)
    elif text == "🔑 Мои карты NFC": await show_my_cards(update, context)
    elif text == "🔓 Открыть шкафчик": await open_locker_cmd(update, context)
    elif text == "🔒 Закрыть шкафчик": await close_locker_cmd(update, context)
    elif text == "🏁 Завершить аренду": await end_rental(update, context)
    elif text == "📞 Поддержка": await support_command(update, context)
    elif text == "🛠️ Админ панель": await show_admin_panel(update, context)
    elif text == "🌐 Веб-сайт": await show_website_info(update, context)
    else: await update.message.reply_text("Используйте кнопки для управления")

async def show_admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_USER_ID: return
    keyboard = [
        [InlineKeyboardButton("📊 Статус всех шкафов", callback_data="admin_status")],
        [InlineKeyboardButton("👥 Активные аренды", callback_data="admin_rentals")],
        [InlineKeyboardButton("🔭 Обращения в поддержку", callback_data="admin_support")],
        [InlineKeyboardButton("🔄 Обновить данные", callback_data="admin_refresh")]
    ]
    await update.message.reply_text("🛠️ Админ панель", reply_markup=InlineKeyboardMarkup(keyboard))

async def handle_admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "admin_status": await show_admin_status(query)
    elif query.data == "admin_rentals": await show_admin_rentals(query)
    elif query.data == "admin_support": await show_admin_support_menu(query)
    elif query.data == "admin_refresh": await show_admin_panel_query(query)

async def show_admin_status(query):
    lockers = db.get_all_lockers_status()
    text = "📊 Статус шкафчиков:\n\n"
    for locker in lockers:
        status = "🔴 Занят" if locker['status'] == 'rented' else "🟢 Свободен"
        online = "Online" if locker['locker_number'] == 1 and esp32.check_online(1) else ""
        text += f"#{locker['locker_number']}: {status} {online}\n"
    keyboard = [[InlineKeyboardButton("↩️ Назад", callback_data="admin_back")]]
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))

async def show_admin_rentals(query):
    rentals = db.get_all_active_rentals()
    if not rentals:
        await query.edit_message_text("👥 Нет активных аренд", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("↩️ Назад", callback_data="admin_back")]]))
        return
    text = "👥 Активные аренды:\n\n"
    keyboard = []
    for rental in rentals:
        text += f"#{rental['locker_number']} - {rental['username']} (ID: {rental['user_id']})\n"
        keyboard.append([InlineKeyboardButton(f"🏁 Завершить #{rental['locker_number']}", callback_data=f"admin_end_{rental['id']}")])
    keyboard.append([InlineKeyboardButton("↩️ Назад", callback_data="admin_back")])
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))

async def show_admin_support_menu(query):
    tickets = db.get_all_tickets()
    if not tickets:
        await query.edit_message_text("🔭 Нет обращений", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("↩️ Назад", callback_data="admin_back")]]))
        return
    text = "📞 Активные обращения:\n\n"
    keyboard = []
    for ticket in tickets[:10]:
        unread = "🔴" if ticket['unread_count'] > 0 else ""
        keyboard.append([InlineKeyboardButton(f"{unread} #{ticket['id']} {ticket['subject']}", callback_data=f"view_ticket_{ticket['id']}")])
    keyboard.append([InlineKeyboardButton("↩️ Назад", callback_data="admin_back")])
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))

async def handle_admin_actions(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "admin_back": await show_admin_panel_query(query)
    elif query.data.startswith("view_ticket_"):
        ticket_id = int(query.data.split("_")[2])
        ticket = db.get_ticket(ticket_id)
        messages = db.get_ticket_messages(ticket_id)
        db.mark_ticket_read(ticket_id)
        text = f"🎫 Обращение #{ticket_id}\n\n"
        for msg in messages[-10:]:
            sender = "👤" if msg['sender'] == 'user' else "👮‍♂️"
            text += f"{sender}: {msg['message']}\n"
        keyboard = [[InlineKeyboardButton("↩️ Ответить", callback_data=f"reply_ticket_{ticket_id}")], [InlineKeyboardButton("✅ Решено", callback_data=f"resolve_ticket_{ticket_id}")], [InlineKeyboardButton("🔙 Назад", callback_data="admin_support")]]
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
    elif query.data.startswith("reply_ticket_"):
        ticket_id = int(query.data.split("_")[2])
        context.user_data['admin_reply_ticket_id'] = ticket_id
        await query.message.reply_text(f"✍️ Ответ для #{ticket_id}:")
    elif query.data.startswith("resolve_ticket_"):
        ticket_id = int(query.data.split("_")[2])
        db.resolve_ticket(ticket_id)
        await query.edit_message_text(f"✅ Обращение #{ticket_id} закрыто.")
    elif query.data.startswith("admin_end_"):
        rental_id = int(query.data.split("_")[2])
        user_id = db.complete_rental(rental_id)
        if user_id:
            await notify_user(user_id, "⚠️ Ваша аренда была завершена администратором.")
        await query.edit_message_text(f"✅ Аренда #{rental_id} принудительно завершена.")

async def show_admin_panel_query(query):
    keyboard = [[InlineKeyboardButton("📊 Статус", callback_data="admin_status")], [InlineKeyboardButton("👥 Аренды", callback_data="admin_rentals")], [InlineKeyboardButton("🔭 Поддержка", callback_data="admin_support")]]
    await query.edit_message_text("🛠️ Админ панель", reply_markup=InlineKeyboardMarkup(keyboard))

async def show_website_info(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"🌐 Веб-админ панель\n\nДоступ: http://localhost:5000\nЛогин: admin / admin123")

async def handle_support_actions(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "create_ticket":
        context.user_data['creating_ticket'] = True
        await query.edit_message_text("✍️ Введите тему обращения:")
    elif query.data.startswith("open_ticket_"):
        ticket_id = int(query.data.split("_")[2])
        context.user_data['active_ticket_id'] = ticket_id
        ticket = db.get_ticket(ticket_id)
        messages = db.get_ticket_messages(ticket_id)
        text = f"🎫 Обращение #{ticket_id}: {ticket['subject']}\n\n"
        for msg in messages[-10:]:
            sender = "👤" if msg['sender'] == 'user' else "👮‍♂️"
            text += f"{sender}: {msg['message']}\n"
        await query.edit_message_text(text)

def main():
    global app_instance
    print("⏳ Инициализация приложения...")
    application = Application.builder().token(BOT_TOKEN).build()
    app_instance = application
    
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CallbackQueryHandler(handle_locker_selection, pattern="^(rent_|cancel)"))
    application.add_handler(CallbackQueryHandler(handle_card_actions, pattern="^(add_real_card_|add_demo_card_|delete_card_|cancel_cards)"))
    application.add_handler(CallbackQueryHandler(handle_admin_panel, pattern="^(admin_status|admin_rentals|admin_support|admin_refresh)"))
    application.add_handler(CallbackQueryHandler(handle_admin_actions, pattern="^(admin_back|admin_end_|view_ticket_|reply_ticket_|resolve_ticket_)"))
    application.add_handler(CallbackQueryHandler(handle_support_actions, pattern="^(create_ticket|open_ticket_)"))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message))
    
    print("🛰️ Запуск JobQueue (опрос ESP32)...")
    application.job_queue.run_repeating(poll_esp32_data, interval=1.0, first=5.0)
    
    print("✅ БОТ ЗАПУЩЕН И ГОТОВ К РАБОТЕ!")
    print("--- Нажмите Ctrl+C для остановки ---")
    application.run_polling()

if __name__ == '__main__':
    main()

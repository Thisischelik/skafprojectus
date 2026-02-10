import logging
import requests
import time
from datetime import datetime, timedelta
from telegram import Update, ReplyKeyboardMarkup, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler
from database import LockerDatabase
from config import BOT_TOKEN, ESP32_IP, ADMIN_USER_ID

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

db = LockerDatabase()

class ESP32Client:
    def __init__(self, base_ip=ESP32_IP):
        self.base_ip = base_ip
    
    def check_online(self, locker_number):
        try:
            if locker_number == 1 and self.base_ip:
                response = requests.get(f"http://{self.base_ip}/status", timeout=5)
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
                time.sleep(1)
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
                time.sleep(1)
                return True, f"✅ Шкафчик #{locker_number} закрыт (демо)"
        except Exception as e:
            if locker_number == 1:
                return False, f"Ошибка ESP32: {str(e)}"
            else:
                return True, f"✅ Шкафчик #{locker_number} закрыт (демо)"

esp32 = ESP32Client()
app_instance = None

async def notify_user(user_id, message):
    try:
        if app_instance:
            await app_instance.bot.send_message(chat_id=user_id, text=message)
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

async def open_locker(update: Update, context: ContextTypes.DEFAULT_TYPE):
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
        open_count = db.get_open_count(rental[0])
        response = f"🔓 {message}\n📊 Открытий: {open_count}"
        await update.message.reply_text(response)
    else:
        await update.message.reply_text(f"❌ Ошибка: {message}")

async def close_locker(update: Update, context: ContextTypes.DEFAULT_TYPE):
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
        open_count = db.get_open_count(rental[0])
        locker_type = "🟢 Реальный" if locker_number == 1 else "🟡 Демо"
        
        cards = db.get_user_cards(user_id)
        card_count = len(cards)
        
        status_text = f"""
📦 Ваша активная аренда:

🆔 ID: `{user_info['personal_id']}`
🗄️ Шкафчик: #{locker_number}
📋 Тип: {locker_type}
⏰ Осталось: {hours_left}ч {minutes_left}м
🔓 Открытий: {open_count}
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
        
        if card['card_uid'].startswith("DEMO_"):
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
        
        db.create_card_registration_session(user_id, locker_number, duration_seconds=30)
        
        await query.edit_message_text(
            f"⏳ **Режим добавления карты активирован!**\n\n"
            f"У вас есть **30 секунд**, чтобы приложить новую NFC карту к считывателю шкафчика #{locker_number}.\n\n"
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
            
            card_preview = demo_card[:40] + "..." if len(demo_card) > 40 else demo_card
            
            await query.edit_message_text(
                f"✅ Виртуальная карта добавлена!\n\n"
                f"🔑 ID карты: `{card_preview}`\n"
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
                await query.edit_message_text(
                    f"✅ Карта удалена!\n\n"
                    f"🗑️ ID: `{card_uid[:30]}...`",
                    parse_mode='Markdown'
                )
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
    
    cards = db.get_user_cards(user_id)
    card_count = len(cards)
    
    await update.message.reply_text(f"🔄 Завершаю аренду шкафчика #{locker_number}...")
    
    if locker_number == 1:
        esp32.close_locker(locker_number)
    
    db.complete_rental(rental_id)
    
    open_count = db.get_open_count(rental_id)
    duration = datetime.now() - rental[5]
    hours_used = int(duration.total_seconds() // 3600)
    
    summary_text = f"""
🏁 Аренда завершена!

🗄️ Шкафчик: #{locker_number}
📊 Статистика:
⏱️ Время: {hours_used} часов
🔓 Открытий: {open_count} раз
🔑 Удалено карт NFC: {card_count}

✅ Все карты NFC удалены
    """
    
    await update.message.reply_text(summary_text)

async def support_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    context.user_data['awaiting_support'] = True
    
    tickets = db.get_user_tickets(user_id)
    
    keyboard = []
    
    keyboard.append([InlineKeyboardButton("➕ Создать новое обращение", callback_data="create_ticket")])
    
    if tickets:
        for ticket in tickets[:5]:
            status_icon = "🟢" if ticket['status'] == 'open' else "✅"
            btn_text = f"{status_icon} {ticket['subject']} (#{ticket['id']})"
            keyboard.append([InlineKeyboardButton(btn_text, callback_data=f"open_ticket_{ticket['id']}")])
    
    await update.message.reply_text(
        "📞 Служба поддержки\n\n"
        "Выберите тему обращения или создайте новую:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    
    await update.message.reply_text(
        "Для выхода нажмите кнопку ниже:",
        reply_markup=ReplyKeyboardMarkup([["❌ Выйти из поддержки"]], resize_keyboard=True)
    )

async def handle_support_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get('awaiting_support'):
        user_id = update.effective_user.id
        message_text = update.message.text
        
        if message_text == "❌ Выйти из поддержки":
            context.user_data['awaiting_support'] = False
            context.user_data.pop('active_ticket_id', None)
            context.user_data.pop('creating_ticket', None)
            await update.message.reply_text("Вы вышли из режима поддержки.", reply_markup=ReplyKeyboardMarkup([["🗄️ Арендовать шкафчик"], ["📊 Моя аренда", "🔑 Мои карты NFC"], ["🔓 Открыть шкафчик", "🔒 Закрыть шкафчик"], ["🏁 Завершить аренду", "📞 Поддержка"]], resize_keyboard=True))
            return

        if context.user_data.get('creating_ticket'):
            subject = message_text
            ticket_id = db.create_ticket(user_id, subject)
            context.user_data['active_ticket_id'] = ticket_id
            context.user_data['creating_ticket'] = False
            
            await update.message.reply_text(
                f"✅ Обращение #{ticket_id} создано!\n"
                f"Тема: {subject}\n\n"
                f"Теперь опишите вашу проблему подробнее:"
            )
            return

        active_ticket_id = context.user_data.get('active_ticket_id')
        if active_ticket_id:
            db.add_ticket_message(active_ticket_id, user_id, 'user', message_text)
            await update.message.reply_text("✅ Сообщение отправлено")
        else:
            await update.message.reply_text("⚠️ Сначала выберите обращение или создайте новое.")
            await support_command(update, context)

async def show_admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id != ADMIN_USER_ID:
        await update.message.reply_text("❌ Доступ запрещен")
        return
    
    keyboard = [
        [InlineKeyboardButton("📊 Статус всех шкафов", callback_data="admin_status")],
        [InlineKeyboardButton("👥 Активные аренды", callback_data="admin_rentals")],
        [InlineKeyboardButton("🔭 Обращения в поддержку", callback_data="admin_support")],
        [InlineKeyboardButton("🔄 Обновить данные", callback_data="admin_refresh")]
    ]
    
    await update.message.reply_text(
        "🛠️ Админ панель\n\n"
        "Выберите раздел для управления:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def handle_admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    
    if user_id != ADMIN_USER_ID:
        await query.edit_message_text("❌ Доступ запрещен")
        return
    
    if query.data == "admin_status":
        await show_admin_status(query)
    elif query.data == "admin_rentals":
        await show_admin_rentals(query)
    elif query.data == "admin_support":
        await show_admin_support_menu(query)
    elif query.data == "admin_refresh":
        await show_admin_panel_query(query)

async def handle_support_actions(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if query.data == "create_ticket":
        context.user_data['creating_ticket'] = True
        await query.edit_message_text("✍️ Введите тему вашего обращения (например: 'Не открывается шкаф'):")
        
    elif query.data.startswith("open_ticket_"):
        ticket_id = int(query.data.split("_")[2])
        context.user_data['active_ticket_id'] = ticket_id
        
        ticket = db.get_ticket(ticket_id)
        messages = db.get_ticket_messages(ticket_id)
        
        history_text = f"🎫 Обращение #{ticket['id']}: {ticket['subject']}\n\n"
        if not messages:
            history_text += "История пуста."
        else:
            for msg in messages[-10:]:
                sender = "👤" if msg['sender'] == 'user' else "👮‍♂️"
                history_text += f"{sender}: {msg['message']}\n"
        
        history_text += "\n✍️ Напишите сообщение для ответа:"
        
        await query.edit_message_text(history_text)

async def show_admin_status(query):
    lockers = db.get_all_lockers_status()
    text = "📊 Статус шкафчиков:\n\n"
    
    for locker in lockers:
        status = "🔴 Занят" if locker['status'] == 'rented' else "🟢 Свободен"
        if locker['locker_number'] == 1:
            online = "Online" if esp32.check_online(1) else "Offline"
            text += f"#{locker['locker_number']} (Real): {status} [{online}]\n"
        else:
            text += f"#{locker['locker_number']} (Demo): {status}\n"
            
    keyboard = [[InlineKeyboardButton("↩️ Назад", callback_data="admin_back")]]
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))

async def show_admin_rentals(query):
    rentals = db.get_all_active_rentals()
    
    if not rentals:
        keyboard = [[InlineKeyboardButton("↩️ Назад", callback_data="admin_back")]]
        await query.edit_message_text(
            "👥 Нет активных аренд",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return
        
    text = "👥 Активные аренды:\n\n"
    keyboard = []
    
    for rental in rentals:
        user = db.get_user_info(rental['user_id'])
        time_left = datetime.fromisoformat(rental['end_time']) - datetime.now()
        hours = int(time_left.total_seconds() // 3600)
        
        text += f"#{rental['locker_number']} - {user['username']} (ID: {user['personal_id']})\n"
        text += f"⏳ Осталось: {hours}ч\n"
        text += "—" * 10 + "\n"
        
        keyboard.append([InlineKeyboardButton(f"🏁 Завершить #{rental['locker_number']}", callback_data=f"admin_end_{rental['id']}")])
        
    keyboard.append([InlineKeyboardButton("↩️ Назад", callback_data="admin_back")])
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))

async def show_admin_support_menu(query):
    tickets = db.get_all_tickets()
    
    if not tickets:
        keyboard = [[InlineKeyboardButton("↩️ Назад", callback_data="admin_back")]]
        await query.edit_message_text(
            "🔭 Нет активных обращений",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return
    
    text = "📞 Активные обращения:\n\n"
    keyboard = []
    
    for ticket in tickets[:10]:
        unread = "🔴" if ticket['unread_count'] > 0 else ""
        status = "🟢" if ticket['status'] == 'open' else "✅"
        last_msg = ticket['last_message'][:20] + "..." if ticket['last_message'] else "Нет сообщений"
        
        button_text = f"{unread} {status} #{ticket['id']} {ticket['subject']}"
        keyboard.append([InlineKeyboardButton(button_text, callback_data=f"view_ticket_{ticket['id']}")])
        
        text += f"{unread} #{ticket['id']} {ticket['subject']} ({ticket['first_name']})\n"
        text += f"💬 {last_msg}\n"
        text += "—" * 15 + "\n"
    
    keyboard.append([InlineKeyboardButton("🔄 Обновить", callback_data="admin_support")])
    keyboard.append([InlineKeyboardButton("↩️ Назад", callback_data="admin_back")])
    
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))

async def show_admin_ticket_history(query, ticket_id):
    ticket = db.get_ticket(ticket_id)
    messages = db.get_ticket_messages(ticket_id)
    
    db.mark_ticket_read(ticket_id)
    
    text = f"🎫 Обращение #{ticket['id']}\n"
    text += f"👤 {ticket['first_name']} (@{ticket['username']})\n"
    text += f"📝 Тема: {ticket['subject']}\n"
    text += f"📊 Статус: {ticket['status']}\n\n"
    
    if not messages:
        text += "История сообщений пуста"
    else:
        for msg in messages[-10:]:
            sender = "👤" if msg['sender'] == 'user' else "👮‍♂️"
            time_str = datetime.fromisoformat(msg['created_at']).strftime('%H:%M')
            text += f"{sender} [{time_str}] {msg['message']}\n"
    
    keyboard = [
        [InlineKeyboardButton("↩️ Ответить", callback_data=f"reply_ticket_{ticket_id}")],
        [InlineKeyboardButton("✅ Решено", callback_data=f"resolve_ticket_{ticket_id}")],
        [InlineKeyboardButton("🔙 К списку", callback_data="admin_support")]
    ]
    
    try:
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
    except:
        await query.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard))

async def handle_admin_actions(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if query.data == "admin_back":
        await show_admin_panel_query(query)
    
    elif query.data.startswith("admin_end_"):
        rental_id = int(query.data.split("_")[2])
        rental = db.get_rental_by_id(rental_id)
        if rental:
            user_id = rental[1]
            locker_number = rental[3]
            db.complete_rental(rental_id)
            notification = f"⚠️ Уведомление от администратора\n\n🛠️ Ваша аренда была завершена администратором\n🗄️ Шкафчик: #{locker_number}"
            await notify_user(user_id, notification)
        await query.edit_message_text("✅ Аренда завершена администратором")
        await show_admin_rentals(query)
    
    elif query.data.startswith("view_ticket_"):
        ticket_id = int(query.data.split("_")[2])
        await show_admin_ticket_history(query, ticket_id)
        
    elif query.data.startswith("reply_ticket_"):
        ticket_id = int(query.data.split("_")[2])
        context.user_data['admin_reply_ticket_id'] = ticket_id
        await query.message.reply_text(
            f"✍️ Введите ответ для обращения #{ticket_id}:\n"
            "Для отмены введите /cancel"
        )
        
    elif query.data.startswith("resolve_ticket_"):
        ticket_id = int(query.data.split("_")[2])
        ticket = db.get_ticket(ticket_id)
        
        db.resolve_ticket(ticket_id)
        
        resolve_msg = f"✅ Ваше обращение #{ticket_id} ('{ticket['subject']}') отмечено как решённое."
        db.add_ticket_message(ticket_id, ADMIN_USER_ID, 'admin', resolve_msg)
        await notify_user(ticket['user_id'], resolve_msg)
        
        await query.message.reply_text(f"✅ Обращение #{ticket_id} закрыто.")
        await show_admin_support_menu(query)

async def handle_admin_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id == ADMIN_USER_ID and 'admin_reply_ticket_id' in context.user_data:
        ticket_id = context.user_data['admin_reply_ticket_id']
        message_text = update.message.text
        
        if message_text == "/cancel":
            del context.user_data['admin_reply_ticket_id']
            await update.message.reply_text("❌ Ответ отменен")
            return

        ticket = db.get_ticket(ticket_id)
        
        db.add_ticket_message(ticket_id, user_id, 'admin', message_text)
        
        await notify_user(ticket['user_id'], f"👮‍♂️ Ответ поддержки (Обращение #{ticket_id}):\n{message_text}")
        
        await update.message.reply_text(f"✅ Ответ отправлен в обращение #{ticket_id}")
        
        del context.user_data['admin_reply_ticket_id']

async def show_admin_panel_query(query):
    keyboard = [
        [InlineKeyboardButton("📊 Статус всех шкафов", callback_data="admin_status")],
        [InlineKeyboardButton("👥 Активные аренды", callback_data="admin_rentals")],
        [InlineKeyboardButton("🔭 Обращения в поддержку", callback_data="admin_support")],
        [InlineKeyboardButton("🔄 Обновить данные", callback_data="admin_refresh")]
    ]
    
    await query.edit_message_text(
        "🛠️ Админ панель\n\n"
        "Данные обновлены! Выберите раздел для управления:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def show_website_info(update: Update, context: ContextTypes.DEFAULT_TYPE):
    website_text = """
🌐 Веб-админ панель

📊 Доступные функции:
• Просмотр всех шкафов и их статуса
• Управление активными арендами
• Просмотр пользователей и их карт
• Ответы на обращения в поддержку (ТОЛЬКО ПРОСМОТР)
• Управление ESP32

🔗 Доступ: http://localhost:5000
🔑 Логин: admin / admin123

⚠️ Важно: Отвечать на обращения можно только через Telegram бота!
    """
    await update.message.reply_text(website_text)

async def handle_text_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    text = update.message.text
    
    if user_id == ADMIN_USER_ID and context.user_data.get('admin_reply_ticket_id'):
        await handle_admin_message(update, context)
        return
    
    if context.user_data.get('awaiting_support'):
        await handle_support_message(update, context)
        return
    
    # Обработка обычных команд
    if text == "🗄️ Арендовать шкафчик":
        await rent_locker(update, context)
    elif text == "📊 Моя аренда":
        await check_rental_status(update, context)
    elif text == "🔑 Мои карты NFC":
        await show_my_cards(update, context)
    elif text == "🔓 Открыть шкафчик":
        await open_locker(update, context)
    elif text == "🔒 Закрыть шкафчик":
        await close_locker(update, context)
    elif text == "🏁 Завершить аренду":
        await end_rental(update, context)
    elif text == "📞 Поддержка":
        await support_command(update, context)
    elif text == "🛠️ Админ панель":
        await show_admin_panel(update, context)
    elif text == "🌐 Веб-сайт":
        await show_website_info(update, context)
    else:
        await update.message.reply_text("Используйте кнопки для управления")

async def get_my_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    await update.message.reply_text(f"🆔 Ваш Telegram ID: `{user_id}`", parse_mode='Markdown')

def check_expired_rentals():
    try:
        expired = db.get_expired_rentals()
        for rental in expired:
            db.complete_rental(rental[0])
            logger.info(f"Автозавершена аренда #{rental[0]}")
    except Exception as e:
        logger.error(f"Ошибка проверки аренд: {e}")

def main():
    global app_instance
    application = Application.builder().token(BOT_TOKEN).build()
    app_instance = application
    
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("myid", get_my_id))
    application.add_handler(CommandHandler("rent", rent_locker))
    application.add_handler(CommandHandler("open", open_locker))
    application.add_handler(CommandHandler("close", close_locker))
    application.add_handler(CommandHandler("myrental", check_rental_status))
    application.add_handler(CommandHandler("mycards", show_my_cards))
    application.add_handler(CommandHandler("end", end_rental))
    application.add_handler(CommandHandler("support", support_command))
    application.add_handler(CommandHandler("admin", show_admin_panel))
    application.add_handler(CommandHandler("website", show_website_info))
    
    application.add_handler(CallbackQueryHandler(handle_locker_selection, pattern="^(rent_|cancel)"))
    application.add_handler(CallbackQueryHandler(handle_card_actions, pattern="^(add_demo_card_|delete_card_|cancel_cards)"))
    application.add_handler(CallbackQueryHandler(handle_admin_panel, pattern="^(admin_status|admin_rentals|admin_support|admin_refresh)"))
    application.add_handler(CallbackQueryHandler(handle_admin_actions, pattern="^(admin_back|admin_end_|view_ticket_|reply_ticket_|resolve_ticket_)"))
    application.add_handler(CallbackQueryHandler(handle_support_actions, pattern="^(create_ticket|open_ticket_)"))
    
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message))
    
    check_expired_rentals()
    
    logger.info("🤖 Telegram бот запущен!")
    logger.info("🌐 Веб-сайт доступен по адресу: http://localhost:5000")
    application.run_polling()

if __name__ == '__main__':
    main()
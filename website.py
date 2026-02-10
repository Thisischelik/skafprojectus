from flask import Flask, jsonify, request, render_template, send_from_directory
from flask_cors import CORS
from database import LockerDatabase
import json
from datetime import datetime, timedelta
import logging
import requests
from config import BOT_TOKEN
import pytz
import threading
import time

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__, static_folder='.', template_folder='.')
CORS(app)

db = LockerDatabase()

API_KEY = "secret-key-12345"

MOSCOW_TZ = pytz.timezone('Europe/Moscow')

def check_api_key():
    api_key = request.args.get('api_key') or request.headers.get('X-API-Key')
    if api_key != API_KEY:
        return False
    return True

def send_telegram_notification_async(user_id, message):
    def send():
        try:
            if not BOT_TOKEN:
                logger.error("BOT_TOKEN не найден в конфигурации")
                return

            url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
            data = {
                "chat_id": user_id,
                "text": message,
                "parse_mode": "Markdown"
            }

            logger.info(f"Отправка уведомления пользователю {user_id}")
            response = requests.post(url, json=data, timeout=10)

            if response.status_code == 200:
                logger.info(f"Уведомление успешно отправлено пользователю {user_id}")
            else:
                logger.error(f"Ошибка Telegram API: {response.status_code} - {response.text}")
        except Exception as e:
            logger.error(f"Ошибка отправки уведомления: {e}")

    thread = threading.Thread(target=send)
    thread.daemon = True
    thread.start()

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/style.css')
def style():
    return app.send_static_file('style.css')

@app.route('/script.js')
def script():
    return app.send_static_file('script.js')

@app.route('/api/lockers', methods=['GET'])
def get_lockers():
    if not check_api_key():
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        lockers = db.get_all_lockers_status()
        result = [dict(l) for l in lockers]
        logger.info(f"Загружено {len(result)} шкафов")

        db.log_website_action('view_lockers', {
            'admin': 'Веб-админ',
            'count': len(result),
            'action': 'Просмотр списка шкафов'
        })

        return jsonify(result)
    except Exception as e:
        logger.error(f"Ошибка загрузки шкафов: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/rentals/active', methods=['GET'])
def get_active_rentals():
    if not check_api_key():
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        rentals = db.get_all_active_rentals()
        result = [dict(r) for r in rentals]
        logger.info(f"Загружено {len(result)} активных аренд")

        db.log_website_action('view_rentals', {
            'admin': 'Веб-админ',
            'count': len(result),
            'action': 'Просмотр активных аренд'
        })

        return jsonify(result)
    except Exception as e:
        logger.error(f"Ошибка загрузки аренд: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/users', methods=['GET'])
def get_users():
    if not check_api_key():
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        users = db.get_users_list()
        result = []
        for user in users:
            user_dict = dict(user)

            cards = db.get_user_cards(user['user_id'])
            user_dict['active_cards'] = len(cards)

            active_rental = db.get_active_rental(user['user_id'])
            user_dict['active_rentals'] = 1 if active_rental else 0
            if active_rental:
                user_dict['locker_number'] = active_rental[3]

            result.append(user_dict)

        logger.info(f"Загружено {len(result)} пользователей")

        db.log_website_action('view_users', {
            'admin': 'Веб-админ',
            'count': len(result),
            'action': 'Просмотр списка пользователей'
        })

        return jsonify(result)
    except Exception as e:
        logger.error(f"Ошибка загрузки пользователей: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/stats', methods=['GET'])
def get_stats():
    if not check_api_key():
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        lockers = db.get_all_lockers_status()
        users = db.get_users_list()

        total_lockers = len(lockers)
        occupied_lockers = len([l for l in lockers if l['status'] == 'occupied'])

        rentals = db.get_all_active_rentals()

        result = {
            'total_lockers': total_lockers,
            'occupied_lockers': occupied_lockers,
            'available_lockers': total_lockers - occupied_lockers,
            'total_users': len(users),
            'active_rentals': len(rentals),
            'timestamp': datetime.now().isoformat()
        }

        logger.info(f"Статистика: {result}")
        return jsonify(result)
    except Exception as e:
        logger.error(f"Ошибка получения статистики: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/support', methods=['GET'])
def get_support_tickets():
    if not check_api_key():
        return jsonify({'error': 'Unauthorized'}), 401

    try:

        tickets = db.get_all_tickets()
        result = [dict(t) for t in tickets]

        logger.info(f"Загружено {len(result)} обращений")
        return jsonify(result)
    except Exception as e:
        logger.error(f"Ошибка загрузки обращений: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/support/<int:ticket_id>/history', methods=['GET'])
def get_ticket_history(ticket_id):
    if not check_api_key():
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        messages = db.get_ticket_messages(ticket_id)
        result = [dict(m) for m in messages]

        db.mark_ticket_read(ticket_id)

        return jsonify(result)
    except Exception as e:
        logger.error(f"Ошибка загрузки истории обращения: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/support/<int:ticket_id>/send', methods=['POST'])
def send_ticket_message(ticket_id):
    if not check_api_key():
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        data = request.get_json()
        if not data or 'message' not in data:
            return jsonify({'success': False, 'error': 'Нет сообщения'}), 400

        message = data['message']
        ticket = db.get_ticket(ticket_id)

        if not ticket:
            return jsonify({'success': False, 'error': 'Обращение не найдено'}), 404

        db.add_ticket_message(ticket_id, ticket['user_id'], 'admin', message)

        telegram_message = f"""Ответ от поддержки (Обращение #{ticket_id}):

{message}"""

        send_telegram_notification_async(ticket['user_id'], telegram_message)

        db.log_website_action('support_reply', {
            'admin': 'Веб-админ',
            'ticket_id': ticket_id,
            'user': ticket['first_name'],
            'action': f"Отправлено сообщение в обращение #{ticket_id}"
        })

        return jsonify({
            'success': True,
            'message': 'Сообщение отправлено'
        })

    except Exception as e:
        logger.error(f"Ошибка отправки сообщения: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/support/<int:ticket_id>/resolve', methods=['POST'])
def resolve_ticket(ticket_id):
    if not check_api_key():
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        ticket = db.get_ticket(ticket_id)
        if not ticket:
            return jsonify({'success': False, 'error': 'Обращение не найдено'}), 404

        db.resolve_ticket(ticket_id)

        resolve_msg = f"Ваше обращение #{ticket_id} ('{ticket['subject']}') отмечено как решённое."
        db.add_ticket_message(ticket_id, ticket['user_id'], 'admin', resolve_msg)
        send_telegram_notification_async(ticket['user_id'], resolve_msg)

        db.log_website_action('support_resolve', {
            'admin': 'Веб-админ',
            'ticket_id': ticket_id,
            'user': ticket['first_name'],
            'action': f"Обращение #{ticket_id} отмечено как решённое"
        })

        return jsonify({'success': True, 'message': 'Обращение закрыто'})
    except Exception as e:
        logger.error(f"Ошибка закрытия обращения: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/rental/end/<int:rental_id>', methods=['POST'])
def end_rental(rental_id):
    if not check_api_key():
        return jsonify({'error': 'Unauthorized'}), 401

    try:

        rental = db.get_rental_by_id(rental_id)

        if not rental:

            rental = db.get_rental_by_user_id(rental_id)
            if not rental:
                return jsonify({'success': False, 'error': 'Аренда не найдена'}), 404

        cursor = db.conn.cursor()
        cursor.execute('SELECT first_name FROM users WHERE user_id = ?', (rental[1],))
        user_info = cursor.fetchone()
        user_name = user_info['first_name'] if user_info else 'Неизвестно'

        db.complete_rental(rental[0])

        telegram_message = f"""Уведомление от администратора

Ваша аренда была завершена администратором
Шкафчик: #{rental[3]}
Дата: {datetime.now().strftime('%d.%m.%Y %H:%M')}

Все ваши NFC карты были удалены
Если у вас есть вопросы, обратитесь в поддержку"""

        send_telegram_notification_async(rental[1], telegram_message)

        logger.info(f"Аренда #{rental[0]} завершена администратором")

        db.log_website_action('end_rental', {
            'admin': 'Веб-админ',
            'rental_id': rental[0],
            'user': user_name,
            'user_id': rental[1],
            'locker_number': rental[3],
            'action': f"Завершена аренда шкафа #{rental[3]} пользователя {user_name}"
        })

        return jsonify({'success': True, 'message': 'Аренда завершена, пользователь уведомлён'})
    except Exception as e:
        logger.error(f"Ошибка завершения аренды: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/esp32/status', methods=['GET'])
def esp32_status():
    if not check_api_key():
        return jsonify({'error': 'Unauthorized'}), 401

    try:

        return jsonify({
            'online': False,
            'isOpen': False,
            'cards': 0,
            'uptime': '0d 0h 0m',
            'last_seen': datetime.now().isoformat()
        })
    except Exception as e:
        logger.error(f"Ошибка получения статуса ESP32: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/esp32/action/<action>', methods=['POST'])
def esp32_action(action):
    if not check_api_key():
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        if action not in ['open', 'close', 'clear']:
            return jsonify({'success': False, 'error': 'Неизвестное действие'}), 400

        db.log_website_action('esp32_action', {'action': action})

        logger.info(f"Команда {action} для ESP32")

        return jsonify({
            'success': True,
            'action': action,
            'message': f'Команда {action} отправлена на ESP32'
        })
    except Exception as e:
        logger.error(f"Ошибка выполнения команды ESP32: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/logs', methods=['GET'])
def get_logs():
    if not check_api_key():
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        cursor = db.conn.cursor()

        limit = request.args.get('limit', 100, type=int)

        cursor.execute('''
            SELECT * FROM website_logs
            ORDER BY created_at DESC
            LIMIT ?
        ''', (limit,))

        logs = cursor.fetchall()
        result = []

        for log in logs:
            log_dict = dict(log)

            try:
                utc_time = datetime.strptime(log['created_at'], '%Y-%m-%d %H:%M:%S')
                utc_time = pytz.utc.localize(utc_time)
                moscow_time = utc_time.astimezone(MOSCOW_TZ)
                log_dict['created_at'] = moscow_time.strftime('%Y-%m-%d %H:%M:%S')
            except:

                pass
            result.append(log_dict)

        logger.info(f"Загружено {len(result)} логов")
        return jsonify(result)
    except Exception as e:
        logger.error(f"Ошибка загрузки логов: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/user/cards/<int:user_id>', methods=['GET'])
def get_user_cards(user_id):
    if not check_api_key():
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        cards = db.get_user_cards(user_id)
        result = [dict(c) for c in cards]
        return jsonify(result)
    except Exception as e:
        logger.error(f"Ошибка загрузки карт пользователя: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/cards/all', methods=['GET'])
def get_all_cards():
    if not check_api_key():
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        cards = db.get_all_cards()
        result = [dict(c) for c in cards]
        return jsonify(result)
    except Exception as e:
        logger.error(f"Ошибка загрузки всех карт: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/card/delete/<card_uid>', methods=['POST'])
def delete_card(card_uid):
    if not check_api_key():
        return jsonify({'error': 'Unauthorized'}), 401

    try:

        card = db.get_card_by_uid(card_uid)
        if not card:
            return jsonify({'success': False, 'error': 'Карта не найдена'})

        success = db.delete_rfid_card(card_uid)
        if success:
            db.log_website_action('delete_card', {
                'admin': 'Веб-админ',
                'card_uid': card_uid[:20] + '...' if len(card_uid) > 20 else card_uid,
                'user_id': card['user_id'],
                'action': 'Удалена NFC карта'
            })
            return jsonify({'success': True, 'message': 'Карта удалена'})
        else:
            return jsonify({'success': False, 'error': 'Карта не найдена'})
    except Exception as e:
        logger.error(f"Ошибка удаления карты: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/card/create', methods=['POST'])
def create_card():
    if not check_api_key():
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        data = request.get_json()
        if not data or 'user_id' not in data or 'locker_number' not in data:
            return jsonify({'success': False, 'error': 'Недостаточно данных'}), 400

        user_id = data['user_id']
        locker_number = data['locker_number']

        if int(locker_number) == 1:
            return jsonify({'success': False, 'error': 'Нельзя добавить демо-карту к реальному шкафу'}), 400

        demo_card = db.create_demo_card(user_id, locker_number)

        db.log_website_action('create_card', {
            'admin': 'Веб-админ',
            'user_id': user_id,
            'locker_number': locker_number,
            'card_uid': demo_card[:20] + '...' if len(demo_card) > 20 else demo_card,
            'action': 'Создана демо-карта'
        })

        return jsonify({'success': True, 'card_uid': demo_card, 'message': 'Демо-карта создана'})
    except Exception as e:
        logger.error(f"Ошибка создания карты: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/esp32/check_card', methods=['GET'])
def check_card():
    uid = request.args.get('uid')
    locker_number = request.args.get('locker_number', 1)

    if not uid:
        return jsonify({"access": False, "error": "No UID"}), 400

    try:

        card = db.get_card_by_uid(uid)

        if card:

            rental = db.get_active_rental(card['user_id'])
            if rental and rental[3] == int(locker_number):

                 db.log_access(rental[0], "rfid")
                 return jsonify({"access": True, "message": "Access Granted"})
            else:
                 return jsonify({"access": False, "message": "Rental Expired or Wrong Locker"})

        reg_session = db.get_card_registration_session(locker_number)
        if reg_session:
            user_id = reg_session['user_id']

            rental = db.get_active_rental(user_id)
            if rental and rental[3] == int(locker_number):

                db.add_rfid_card(uid, user_id, locker_number, rental[0])
                db.delete_card_registration_session(reg_session['id'])

                msg = f"Новая карта успешно привязана!\nUID: `{uid}`"
                send_telegram_notification_async(user_id, msg)

                db.log_access(rental[0], "rfid_register_session")
                return jsonify({"access": True, "message": "Card Registered via Session"})

        rental_row = db.get_active_rental_by_locker(locker_number)
        if rental_row:
            user_id = rental_row['user_id']
            rental_id = rental_row['id']

            user_cards = db.get_user_cards(user_id)
            if not user_cards:

                db.add_rfid_card(uid, user_id, locker_number, rental_id)
                db.log_access(rental_id, "rfid_register")
                return jsonify({"access": True, "message": "Card Registered & Access Granted"})

        return jsonify({"access": False, "message": "Access Denied"})

    except Exception as e:
        logger.error(f"ESP32 Check Error: {e}")
        return jsonify({"access": False, "error": str(e)}), 500

@app.route('/api/esp32/sync', methods=['GET'])
def sync_cards():
    locker_number = request.args.get('locker_number', 1)
    try:

        rental = db.get_active_rental_by_locker(locker_number)
        if not rental:
            return "NO_RENTAL"

        cards = db.get_user_cards(rental['user_id'])
        if not cards:
            return "NO_CARDS"

        uids = [card['card_uid'] for card in cards]
        return ",".join(uids)
    except Exception as e:
        logger.error(f"Sync error: {e}")
        return "ERROR"

if __name__ == '__main__':
    print("=" * 50)
    print("Админ панель умных шкафов")
    print("=" * 50)
    print("Адрес: http://localhost:5000")
    print("Логин: admin / admin123")
    print("=" * 50)

    app.run(debug=True, host='0.0.0.0', port=5000, use_reloader=False)

import sqlite3
from datetime import datetime, timedelta
import logging
import hashlib
import time
import json
import uuid

logger = logging.getLogger(__name__)

class LockerDatabase:
    def __init__(self, db_path='locker_system.db'):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.create_tables()
        self.init_lockers()

    def create_tables(self):
        cursor = self.conn.cursor()

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                personal_id TEXT UNIQUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS lockers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                locker_number INTEGER UNIQUE,
                locker_type TEXT DEFAULT 'demo',
                status TEXT DEFAULT 'available',
                current_user_id INTEGER,
                rent_start_time TIMESTAMP,
                rent_end_time TIMESTAMP,
                description TEXT
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS rentals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                locker_id INTEGER NOT NULL,
                start_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                end_time TIMESTAMP,
                status TEXT DEFAULT 'active',
                FOREIGN KEY (user_id) REFERENCES users (user_id),
                FOREIGN KEY (locker_id) REFERENCES lockers (id)
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS access_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                rental_id INTEGER NOT NULL,
                access_type TEXT,
                opened_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (rental_id) REFERENCES rentals (id)
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS rfid_cards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                card_uid TEXT UNIQUE,
                user_id INTEGER,
                locker_number INTEGER,
                is_active BOOLEAN DEFAULT TRUE,
                registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                rental_id INTEGER,
                FOREIGN KEY (user_id) REFERENCES users (user_id),
                FOREIGN KEY (rental_id) REFERENCES rentals (id)
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS support_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                message TEXT NOT NULL,
                status TEXT DEFAULT 'new',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                admin_response TEXT,
                responded_at TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS website_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT,
                data TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                ticket_id INTEGER,
                sender TEXT NOT NULL,
                message TEXT NOT NULL,
                is_read BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id),
                FOREIGN KEY (ticket_id) REFERENCES support_tickets (id)
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS support_tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                subject TEXT NOT NULL,
                status TEXT DEFAULT 'open',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS card_registration_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                locker_number INTEGER NOT NULL,
                expires_at TIMESTAMP NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        self.conn.commit()
        self.migrate_schema()
        logger.info("Таблицы базы данных проверены")

    def migrate_schema(self):
        cursor = self.conn.cursor()
        try:

            cursor.execute("PRAGMA table_info(chat_messages)")
            columns = [info[1] for info in cursor.fetchall()]
            if 'ticket_id' not in columns:
                logger.info("Миграция: добавление ticket_id в chat_messages")
                cursor.execute("ALTER TABLE chat_messages ADD COLUMN ticket_id INTEGER REFERENCES support_tickets(id)")
                self.conn.commit()
        except Exception as e:
            logger.error(f"Ошибка миграции БД: {e}")

    def init_lockers(self):
        cursor = self.conn.cursor()

        cursor.execute('SELECT COUNT(*) as count FROM lockers')
        count = cursor.fetchone()['count']

        if count == 0:

            lockers_data = [
                (1, 'real', 'available', 'Реальный шкаф с NFC и сервомотором'),
                (2, 'demo', 'available', 'Демо-шкаф #1 (виртуальный)'),
                (3, 'demo', 'available', 'Демо-шкаф #2 (виртуальный)'),
                (4, 'demo', 'available', 'Демо-шкаф #3 (виртуальный)'),
                (5, 'demo', 'available', 'Демо-шкаф #4 (виртуальный)')
            ]

            for locker_number, locker_type, status, description in lockers_data:
                cursor.execute('''
                    INSERT INTO lockers (locker_number, locker_type, status, description)
                    VALUES (?, ?, ?, ?)
                ''', (locker_number, locker_type, status, description))

            self.conn.commit()
            logger.info(f"Создано {len(lockers_data)} шкафчиков")
        else:
            logger.info(f"В базе уже есть {count} шкафчиков")

    def get_users_list(self):
        cursor = self.conn.cursor()
        cursor.execute('SELECT * FROM users ORDER BY created_at DESC')
        return cursor.fetchall()

    def generate_personal_id(self, user_id):
        base_string = f"{user_id}_{time.time()}"
        return hashlib.md5(base_string.encode()).hexdigest()[:8].upper()

    def add_user(self, user_id, username, first_name):
        cursor = self.conn.cursor()
        cursor.execute('SELECT personal_id FROM users WHERE user_id = ?', (user_id,))
        existing_user = cursor.fetchone()

        if existing_user and existing_user['personal_id']:
            personal_id = existing_user['personal_id']
        else:
            personal_id = self.generate_personal_id(user_id)

        cursor.execute('''
            INSERT OR REPLACE INTO users (user_id, username, first_name, personal_id)
            VALUES (?, ?, ?, ?)
        ''', (user_id, username, first_name, personal_id))
        self.conn.commit()
        return personal_id

    def get_available_lockers(self):
        cursor = self.conn.cursor()
        cursor.execute('SELECT * FROM lockers WHERE status = "available" ORDER BY locker_number')
        return cursor.fetchall()

    def get_locker(self, locker_number):
        cursor = self.conn.cursor()
        cursor.execute('SELECT * FROM lockers WHERE locker_number = ?', (locker_number,))
        return cursor.fetchone()

    def rent_locker(self, user_id, locker_number, hours=24):
        cursor = self.conn.cursor()

        active_rental = self.get_active_rental(user_id)
        if active_rental:
            raise Exception("У пользователя уже есть активная аренда")

        locker = self.get_locker(locker_number)
        if not locker or locker['status'] != 'available':
            raise Exception("Шкафчик недоступен")

        start_time = datetime.now()
        end_time = start_time + timedelta(hours=hours)

        cursor.execute('''
            INSERT INTO rentals (user_id, locker_id, start_time, end_time)
            VALUES (?, ?, ?, ?)
        ''', (user_id, locker['id'], start_time, end_time))

        rental_id = cursor.lastrowid

        cursor.execute('''
            UPDATE lockers
            SET status = 'occupied', current_user_id = ?,
                rent_start_time = ?, rent_end_time = ?
            WHERE locker_number = ?
        ''', (user_id, start_time, end_time, locker_number))

        self.conn.commit()
        logger.info(f"Создана аренда #{rental_id} для пользователя {user_id}, шкаф #{locker_number}")
        return rental_id

    def get_active_rental(self, user_id):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT r.*, l.locker_number, l.locker_type
            FROM rentals r
            JOIN lockers l ON r.locker_id = l.id
            WHERE r.user_id = ? AND r.status = 'active'
            ORDER BY r.start_time DESC
            LIMIT 1
        ''', (user_id,))

        result = cursor.fetchone()
        if result:
            return (
                result['id'],
                result['user_id'],
                result['locker_id'],
                result['locker_number'],
                result['locker_type'],
                datetime.fromisoformat(result['start_time']),
                datetime.fromisoformat(result['end_time']),
                result['status']
            )
        return None

    def get_user_info(self, user_id):
        cursor = self.conn.cursor()
        cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
        return cursor.fetchone()

    def log_access(self, rental_id, access_type="telegram"):
        cursor = self.conn.cursor()
        cursor.execute('INSERT INTO access_log (rental_id, access_type) VALUES (?, ?)', (rental_id, access_type))
        self.conn.commit()

    def get_open_count(self, rental_id):
        cursor = self.conn.cursor()
        cursor.execute('SELECT COUNT(*) as count FROM access_log WHERE rental_id = ?', (rental_id,))
        result = cursor.fetchone()
        return result['count'] if result else 0

    def complete_rental(self, rental_id):
        cursor = self.conn.cursor()

        cursor.execute('SELECT locker_id, user_id FROM rentals WHERE id = ?', (rental_id,))
        rental = cursor.fetchone()

        if rental:
            cursor.execute('''
                UPDATE lockers
                SET status = 'available', current_user_id = NULL,
                    rent_start_time = NULL, rent_end_time = NULL
                WHERE id = ?
            ''', (rental['locker_id'],))

            cursor.execute('DELETE FROM rfid_cards WHERE rental_id = ?', (rental_id,))

        cursor.execute('UPDATE rentals SET status = "completed" WHERE id = ?', (rental_id,))

        self.conn.commit()
        logger.info(f"Аренда #{rental_id} завершена")
        return rental['user_id'] if rental else None

    def get_expired_rentals(self):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT r.*, l.locker_number
            FROM rentals r
            JOIN lockers l ON r.locker_id = l.id
            WHERE r.status = 'active' AND r.end_time < CURRENT_TIMESTAMP
        ''')

        results = cursor.fetchall()
        expired = []
        for result in results:
            expired.append((
                result['id'],
                result['user_id'],
                result['locker_id'],
                result['locker_number'],
                datetime.fromisoformat(result['start_time']),
                datetime.fromisoformat(result['end_time']),
                result['status']
            ))
        return expired

    def register_rfid_card(self, card_uid, user_id, locker_number, rental_id):
        cursor = self.conn.cursor()

        cursor.execute('SELECT * FROM rfid_cards WHERE card_uid = ?', (card_uid,))
        existing_card = cursor.fetchone()
        if existing_card:
            raise Exception("Карта уже зарегистрирована")

        cursor.execute('''
            INSERT INTO rfid_cards (card_uid, user_id, locker_number, rental_id)
            VALUES (?, ?, ?, ?)
        ''', (card_uid, user_id, locker_number, rental_id))

        self.conn.commit()
        logger.info(f"Зарегистрирована карта {card_uid} для пользователя {user_id}")
        return True

    def generate_demo_card(self, user_id, locker_number, rental_id):
        demo_card = f"DEMO_{user_id}_{locker_number}_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        try:
            self.register_rfid_card(demo_card, user_id, locker_number, rental_id)
            return demo_card
        except Exception as e:
            raise Exception(f"Не удалось создать демо-карту: {str(e)}")

    def check_rfid_access(self, card_uid, locker_number):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT rc.*, r.status as rental_status
            FROM rfid_cards rc
            LEFT JOIN rentals r ON rc.rental_id = r.id
            WHERE rc.card_uid = ? AND rc.locker_number = ? AND rc.is_active = TRUE
        ''', (card_uid, locker_number))

        card = cursor.fetchone()
        if card and card['rental_status'] == 'active':
            rental = self.get_rental_by_id(card['rental_id'])
            if rental and rental[3] == locker_number:
                self.log_access(rental[0], "rfid")
                return True, "Доступ разрешен"

        return False, "Доступ запрещен"

    def get_rental_by_id(self, rental_id):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT r.*, l.locker_number
            FROM rentals r
            JOIN lockers l ON r.locker_id = l.id
            WHERE r.id = ?
        ''', (rental_id,))

        result = cursor.fetchone()
        if result:
            return (
                result['id'],
                result['user_id'],
                result['locker_id'],
                result['locker_number'],
                datetime.fromisoformat(result['start_time']),
                datetime.fromisoformat(result['end_time']),
                result['status']
            )
        return None

    def get_user_cards(self, user_id):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT rc.*, r.status as rental_status, l.locker_number
            FROM rfid_cards rc
            LEFT JOIN rentals r ON rc.rental_id = r.id
            LEFT JOIN lockers l ON rc.locker_number = l.locker_number
            WHERE rc.user_id = ? AND (r.status = 'active' OR rc.card_uid LIKE 'DEMO_%')
            ORDER BY rc.registered_at DESC
        ''', (user_id,))
        return cursor.fetchall()

    def delete_rfid_card(self, card_uid):
        cursor = self.conn.cursor()
        cursor.execute('DELETE FROM rfid_cards WHERE card_uid = ?', (card_uid,))
        self.conn.commit()
        return cursor.rowcount > 0

    def get_all_active_rentals(self):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT r.*, l.locker_number, l.locker_type, u.first_name, u.username, u.personal_id,
                   (SELECT COUNT(*) FROM access_log WHERE rental_id = r.id) as open_count
            FROM rentals r
            JOIN lockers l ON r.locker_id = l.id
            JOIN users u ON r.user_id = u.user_id
            WHERE r.status = 'active'
            ORDER BY l.locker_number
        ''')
        return cursor.fetchall()

    def get_all_lockers_status(self):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT l.*, u.first_name, u.username, u.personal_id
            FROM lockers l
            LEFT JOIN users u ON l.current_user_id = u.user_id
            ORDER BY l.locker_number
        ''')
        return cursor.fetchall()

    def add_support_message(self, user_id, message):

        active_ticket = self.get_active_ticket(user_id)
        if active_ticket:
            return self.add_ticket_message(active_ticket['id'], user_id, 'user', message)
        else:
            ticket_id = self.create_ticket(user_id, "Общий вопрос")
            return self.add_ticket_message(ticket_id, user_id, 'user', message)

    def add_chat_message(self, user_id, sender, message):

        return self.add_support_message(user_id, message)

    def create_ticket(self, user_id, subject):
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT INTO support_tickets (user_id, subject, status)
            VALUES (?, ?, 'open')
        ''', (user_id, subject))
        self.conn.commit()
        return cursor.lastrowid

    def get_active_ticket(self, user_id):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT * FROM support_tickets
            WHERE user_id = ? AND status = 'open'
            ORDER BY created_at DESC LIMIT 1
        ''', (user_id,))
        return cursor.fetchone()

    def get_user_tickets(self, user_id):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT * FROM support_tickets
            WHERE user_id = ?
            ORDER BY created_at DESC
        ''', (user_id,))
        return cursor.fetchall()

    def get_ticket(self, ticket_id):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT t.*, u.first_name, u.username, u.personal_id
            FROM support_tickets t
            JOIN users u ON t.user_id = u.user_id
            WHERE t.id = ?
        ''', (ticket_id,))
        return cursor.fetchone()

    def add_ticket_message(self, ticket_id, user_id, sender, message):
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT INTO chat_messages (user_id, ticket_id, sender, message, is_read)
            VALUES (?, ?, ?, ?, ?)
        ''', (user_id, ticket_id, sender, message, False))

        cursor.execute('UPDATE support_tickets SET updated_at = CURRENT_TIMESTAMP WHERE id = ?', (ticket_id,))

        self.conn.commit()
        return cursor.lastrowid

    def get_ticket_messages(self, ticket_id):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT * FROM chat_messages
            WHERE ticket_id = ?
            ORDER BY created_at ASC
        ''', (ticket_id,))
        return cursor.fetchall()

    def resolve_ticket(self, ticket_id):
        cursor = self.conn.cursor()
        cursor.execute("UPDATE support_tickets SET status = 'resolved' WHERE id = ?", (ticket_id,))
        self.conn.commit()

    def get_all_tickets(self):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT t.*, u.first_name, u.username, u.personal_id,
                   (SELECT COUNT(*) FROM chat_messages WHERE ticket_id = t.id AND sender = 'user' AND is_read = 0) as unread_count,
                   (SELECT message FROM chat_messages WHERE ticket_id = t.id ORDER BY created_at DESC LIMIT 1) as last_message
            FROM support_tickets t
            JOIN users u ON t.user_id = u.user_id
            ORDER BY
                CASE WHEN t.status = 'open' THEN 0 ELSE 1 END,
                t.updated_at DESC
        ''')
        return cursor.fetchall()

    def mark_ticket_read(self, ticket_id):
        cursor = self.conn.cursor()
        cursor.execute('''
            UPDATE chat_messages
            SET is_read = 1
            WHERE ticket_id = ? AND sender = 'user'
        ''', (ticket_id,))
        self.conn.commit()

    def get_chat_history(self, user_id):

        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT * FROM chat_messages
            WHERE user_id = ?
            ORDER BY created_at ASC
        ''', (user_id,))
        return cursor.fetchall()

    def get_chat_users(self):

        return []

    def mark_chat_read(self, user_id):

        pass

    def get_support_messages(self, status=None):

        return []

    def update_support_message(self, message_id, status, admin_response=None):

        pass

    def log_website_action(self, action, data):
        cursor = self.conn.cursor()
        data_str = json.dumps(data, ensure_ascii=False) if isinstance(data, dict) else str(data)
        cursor.execute('INSERT INTO website_logs (action, data) VALUES (?, ?)', (action, data_str))
        self.conn.commit()
        logger.info(f"Лог: {action} - {data_str}")

    def get_website_stats(self):
        cursor = self.conn.cursor()

        cursor.execute('SELECT COUNT(*) as total_visits FROM website_logs')
        result = cursor.fetchone()
        total_visits = result['total_visits'] if result else 0

        cursor.execute('SELECT COUNT(*) as today_visits FROM website_logs WHERE DATE(created_at) = DATE("now")')
        result = cursor.fetchone()
        today_visits = result['today_visits'] if result else 0

        return {
            'total_visits': total_visits,
            'today_visits': today_visits
        }

    def get_card_by_uid(self, card_uid):
        cursor = self.conn.cursor()
        cursor.execute('SELECT * FROM rfid_cards WHERE card_uid = ?', (card_uid,))
        return cursor.fetchone()

    def get_rental_by_user_id(self, user_id):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT r.*, l.locker_number
            FROM rentals r
            JOIN lockers l ON r.locker_id = l.id
            WHERE r.user_id = ? AND r.status = 'active'
            ORDER BY r.start_time DESC
            LIMIT 1
        ''', (user_id,))

        result = cursor.fetchone()
        if result:
            return (
                result['id'],
                result['user_id'],
                result['locker_id'],
                result['locker_number'],
                'real' if result['locker_id'] == 1 else 'demo',
                datetime.fromisoformat(result['start_time']),
                datetime.fromisoformat(result['end_time']),
                result['status']
            )
        return None

    def get_all_cards(self):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT rc.*, u.first_name, u.username, l.locker_number
            FROM rfid_cards rc
            LEFT JOIN users u ON rc.user_id = u.user_id
            LEFT JOIN lockers l ON rc.locker_number = l.locker_number
            ORDER BY rc.registered_at DESC
        ''')
        return cursor.fetchall()

    def create_demo_card(self, user_id, locker_number):
        cursor = self.conn.cursor()

        cursor.execute('''
            SELECT r.id
            FROM rentals r
            JOIN lockers l ON r.locker_id = l.id
            WHERE r.user_id = ? AND r.status = 'active' AND l.locker_number = ?
        ''', (user_id, locker_number))

        rental = cursor.fetchone()
        if not rental:
            raise Exception("Активная аренда не найдена")

        demo_card = f"DEMO_{user_id}_{locker_number}_{int(time.time())}_{uuid.uuid4().hex[:8]}"

        cursor.execute('''
            INSERT INTO rfid_cards (card_uid, user_id, locker_number, rental_id)
            VALUES (?, ?, ?, ?)
        ''', (demo_card, user_id, locker_number, rental['id']))

        self.conn.commit()
        logger.info(f"Создана демо-карта {demo_card} для пользователя {user_id}")
        return demo_card

    def add_rfid_card(self, card_uid, user_id, locker_number, rental_id):
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT INTO rfid_cards (card_uid, user_id, locker_number, rental_id)
            VALUES (?, ?, ?, ?)
        ''', (card_uid, user_id, locker_number, rental_id))
        self.conn.commit()
        logger.info(f"Добавлена карта {card_uid} для пользователя {user_id}")
        return True

    def create_card_registration_session(self, user_id, locker_number, duration_seconds=30):
        cursor = self.conn.cursor()

        cursor.execute('DELETE FROM card_registration_sessions WHERE locker_number = ?', (locker_number,))

        expires_at = datetime.now() + timedelta(seconds=duration_seconds)

        cursor.execute('''
            INSERT INTO card_registration_sessions (user_id, locker_number, expires_at)
            VALUES (?, ?, ?)
        ''', (user_id, locker_number, expires_at))

        self.conn.commit()
        return True

    def get_card_registration_session(self, locker_number):
        cursor = self.conn.cursor()
        now = datetime.now()

        cursor.execute('''
            SELECT * FROM card_registration_sessions
            WHERE locker_number = ? AND expires_at > ?
            ORDER BY created_at DESC LIMIT 1
        ''', (locker_number, now))

        return cursor.fetchone()

    def delete_card_registration_session(self, session_id):
        cursor = self.conn.cursor()
        cursor.execute('DELETE FROM card_registration_sessions WHERE id = ?', (session_id,))
        self.conn.commit()

    def get_active_rental_by_locker(self, locker_number):
        cursor = self.conn.cursor()
        cursor.execute('''
            SELECT r.*, l.locker_number
            FROM rentals r
            JOIN lockers l ON r.locker_id = l.id
            WHERE l.locker_number = ? AND r.status = 'active'
            LIMIT 1
        ''', (locker_number,))
        return cursor.fetchone()

const API_BASE = 'http://localhost:5000/api';
const API_KEY = 'secret-key-12345';

let currentRentalId = null;
let currentSupportMessageId = null;

async function apiRequest(endpoint, method = 'GET', data = null) {
    const url = `${API_BASE}${endpoint}${endpoint.includes('?') ? '&' : '?'}api_key=${API_KEY}`;
    const options = {
        method: method,
        headers: {
            'Content-Type': 'application/json',
            'X-API-Key': API_KEY
        }
    };

    if (data && (method === 'POST' || method === 'PUT')) {
        options.body = JSON.stringify(data);
    }

    try {
        const response = await fetch(url, options);
        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }
        return await response.json();
    } catch (error) {
        console.error('API Request error:', error);
        showAlert('Ошибка', `Ошибка подключения к серверу: ${error.message}`, 'danger');
        throw error;
    }
}

function updateLastUpdateTime() {
    const now = new Date();
    const timeString = now.toLocaleTimeString('ru-RU');
    const element = document.getElementById('lastUpdate');
    if (element) {
        element.textContent = `Обновлено: ${timeString}`;
    }
}

function showAlert(title, message, type = 'info') {

    const oldAlerts = document.querySelectorAll('.alert');
    oldAlerts.forEach(alert => alert.remove());

    const alertDiv = document.createElement('div');
    alertDiv.className = `alert alert-${type}`;
    alertDiv.innerHTML = `<strong>${title}:</strong> ${message}`;

    const firstTabContent = document.querySelector('.tab-content.active');
    if (firstTabContent) {
        firstTabContent.insertBefore(alertDiv, firstTabContent.firstChild);
    }

    setTimeout(() => {
        if (alertDiv.parentNode) {
            alertDiv.remove();
        }
    }, 5000);
}

function showModal(modalId) {
    const modal = document.getElementById(modalId);
    if (modal) {
        modal.style.display = 'block';
    }
}

function hideModal(modalId) {
    const modal = document.getElementById(modalId);
    if (modal) {
        modal.style.display = 'none';
    }
}

async function loadDashboard() {
    try {
        const stats = await apiRequest('/stats');

        document.getElementById('totalLockers').textContent = stats.total_lockers;
        document.getElementById('occupiedLockers').textContent = stats.occupied_lockers;
        document.getElementById('availableLockers').textContent = stats.available_lockers;
        document.getElementById('totalUsers').textContent = stats.total_users;

        const rentals = await apiRequest('/rentals/active');
        const recentActivity = document.getElementById('recentActivity');

        if (rentals.length === 0) {
            recentActivity.innerHTML = '<p style="color: #666; font-style: italic;">Нет активных аренд</p>';
        } else {
            let html = '';
            const recent = rentals.slice(0, 5);
            recent.forEach(rental => {
                const startTime = new Date(rental.start_time);
                const timeAgo = getTimeAgo(startTime);
                html += `
                    <div style="padding: 5px 0; border-bottom: 1px solid #eee;">
                        <strong>${rental.first_name}</strong> арендовал шкаф #${rental.locker_number}
                        <span style="color: #666; font-size: 12px;">${timeAgo}</span>
                    </div>
                `;
            });
            recentActivity.innerHTML = html;
        }

        updateLastUpdateTime();
    } catch (error) {
        console.error('Ошибка загрузки дашборда:', error);
    }
}

async function loadLockers() {
    try {
        const lockers = await apiRequest('/lockers');
        const tbody = document.getElementById('lockersList');

        if (!tbody) return;

        if (lockers.length === 0) {
            tbody.innerHTML = '<tr><td colspan="9" style="text-align: center;">Нет данных</td></tr>';
            return;
        }

        tbody.innerHTML = lockers.map(locker => {
            let cardsCount = '0';
            let renterName = 'Нет';
            let renterId = '-';
            let rentalEnd = '-';
            let openCount = '0';

            if (locker.status === 'occupied' && locker.current_user_id) {
                renterName = locker.first_name || 'Неизвестно';
                renterId = locker.personal_id || '-';

                if (locker.rent_end_time) {
                    const endTime = new Date(locker.rent_end_time);
                    rentalEnd = endTime.toLocaleString('ru-RU');
                }

                apiRequest(`/user/cards/${locker.current_user_id}`)
                    .then(cards => {
                        cardsCount = cards.length;

                        const row = document.querySelector(`[data-user-id="${locker.current_user_id}"]`);
                        if (row) {
                            const cardCell = row.querySelector('.cards-count');
                            if (cardCell) {
                                cardCell.textContent = cardsCount;
                            }
                        }
                    })
                    .catch(() => {
                        cardsCount = '0';
                    });
            }

            let statusClass = 'status-free';
            let statusText = 'Свободен';

            if (locker.status === 'occupied') {
                statusClass = 'status-active';
                statusText = 'Занят';
            }

            const lockerType = locker.locker_number === 1 ? 'Реальный' : 'Демо';

            return `
                <tr data-user-id="${locker.current_user_id || ''}">
                    <td>${locker.locker_number}</td>
                    <td>${lockerType}</td>
                    <td class="${statusClass}">${statusText}</td>
                    <td>${renterName}</td>
                    <td><code>${renterId}</code></td>
                    <td class="cards-count">${cardsCount}</td>
                    <td>${rentalEnd}</td>
                    <td>${openCount}</td>
                    <td>
                        ${locker.status === 'occupied' ?
                            `<button class="btn btn-danger btn-sm" onclick="showEndRentalModal(${locker.current_user_id})">Завершить аренду</button>` :
                            `<button class="btn btn-secondary btn-sm" disabled>Нет аренды</button>`
                        }
                    </td>
                </tr>
            `;
        }).join('');

        updateLastUpdateTime();
    } catch (error) {
        console.error('Ошибка загрузки шкафов:', error);
    }
}

async function loadRentals() {
    try {
        const rentals = await apiRequest('/rentals/active');
        const tbody = document.getElementById('rentalsList');

        if (!tbody) return;

        if (rentals.length === 0) {
            tbody.innerHTML = '<tr><td colspan="9" style="text-align: center;">Нет активных аренд</td></tr>';
            return;
        }

        tbody.innerHTML = rentals.map(rental => {
            const startTime = new Date(rental.start_time);
            const endTime = new Date(rental.end_time);
            const timeLeft = endTime - new Date();

            let timeLeftText = 'Истекло';
            if (timeLeft > 0) {
                const hours = Math.floor(timeLeft / (1000 * 60 * 60));
                const minutes = Math.floor((timeLeft % (1000 * 60 * 60)) / (1000 * 60));
                timeLeftText = `${hours}ч ${minutes}м`;
            }

            const lockerType = rental.locker_number === 1 ? 'Реальный' : 'Демо';

            return `
                <tr>
                    <td>${rental.id}</td>
                    <td>${rental.first_name} (@${rental.username || 'нет'})</td>
                    <td>#${rental.locker_number}</td>
                    <td>${lockerType}</td>
                    <td>${startTime.toLocaleString('ru-RU')}</td>
                    <td>${endTime.toLocaleString('ru-RU')}</td>
                    <td>${timeLeftText}</td>
                    <td>${rental.open_count || 0}</td>
                    <td>
                        <button class="btn btn-danger btn-sm" onclick="showEndRentalModalById(${rental.id})">Завершить</button>
                    </td>
                </tr>
            `;
        }).join('');

        updateLastUpdateTime();
    } catch (error) {
        console.error('Ошибка загрузки аренд:', error);
    }
}

async function loadUsers() {
    try {
        const users = await apiRequest('/users');
        const tbody = document.getElementById('usersList');

        if (!tbody) return;

        if (users.length === 0) {
            tbody.innerHTML = '<tr><td colspan="8" style="text-align: center;">Нет пользователей</td></tr>';
            return;
        }

        tbody.innerHTML = users.map(user => {
            const registerDate = new Date(user.created_at);
            const activeRental = user.active_rentals > 0 ? 'Да' : 'Нет';
            const status = activeRental === 'Да' ? '<span class="status-active">Активен</span>' : '<span class="status-free">Неактивен</span>';

            let cardsButton = '';

            if (user.active_cards > 0 || user.active_rentals > 0) {
                cardsButton = `<button class="btn btn-info btn-sm" onclick="viewUserCards(${user.user_id}, '${user.first_name}')" title="Просмотр карт">Карты: ${user.active_cards}</button>`;
            } else {
                cardsButton = `<button class="btn btn-secondary btn-sm" disabled>Карты: 0</button>`;
            }

            return `
                <tr>
                    <td>${user.user_id}</td>
                    <td>${user.first_name}</td>
                    <td>@${user.username || 'нет'}</td>
                    <td><code>${user.personal_id}</code></td>
                    <td>${registerDate.toLocaleDateString('ru-RU')}</td>
                    <td>${activeRental}</td>
                    <td>${cardsButton}</td>
                    <td>${status}</td>
                </tr>
            `;
        }).join('');

        updateLastUpdateTime();
    } catch (error) {
        console.error('Ошибка загрузки пользователей:', error);
    }
}

async function loadSupportMessages() {
    try {
        const tickets = await apiRequest('/support');
        const tbody = document.getElementById('supportList');

        if (!tbody) return;

        if (tickets.length === 0) {
            tbody.innerHTML = `
                <tr>
                    <td colspan="7" style="text-align: center; color: #666; font-style: italic;">
                        Нет активных обращений
                    </td>
                </tr>
            `;
            return;
        }

        tbody.innerHTML = tickets.map(ticket => {
            const lastTime = new Date(ticket.updated_at);
            const unreadClass = ticket.unread_count > 0 ? 'status-active' : '';
            const unreadText = ticket.unread_count > 0 ? `${ticket.unread_count} новых` : 'Прочитано';
            const statusText = ticket.status === 'open' ? 'Открыто' : 'Решено';

            const safeName = (ticket.first_name || '').replace(/'/g, "\\'").replace(/"/g, '&quot;');
            const safeSubject = (ticket.subject || '').replace(/'/g, "\\'").replace(/"/g, '&quot;');

            return `
                <tr class="${ticket.unread_count > 0 ? 'font-weight-bold' : ''}">
                    <td>#${ticket.id}</td>
                    <td>${ticket.first_name}</td>
                    <td>${ticket.subject}</td>
                    <td>${ticket.last_message ? ticket.last_message.substring(0, 40) + '...' : '-'}</td>
                    <td>${lastTime.toLocaleString('ru-RU')}</td>
                    <td>${statusText}</td>
                    <td class="${unreadClass}">${unreadText}</td>
                    <td>
                        <button class="btn btn-primary btn-sm" onclick="openChat(${ticket.id}, '${safeName}', '${safeSubject}')">Чат</button>
                    </td>
                </tr>
            `;
        }).join('');

        updateLastUpdateTime();
    } catch (error) {
        console.error('Ошибка загрузки чатов:', error);
    }
}

let currentTicketId = null;
let chatPollInterval = null;

async function openChat(ticketId, userName, subject) {
    currentTicketId = ticketId;

    const modalBody = document.getElementById('replySupportModalBody');

    modalBody.innerHTML = `
        <div class="chat-container" style="display: flex; flex-direction: column; height: 500px;">
            <div style="padding: 10px; background: #e9ecef; border-radius: 5px; margin-bottom: 10px;">
                <strong>Тема:</strong> ${subject}
            </div>
            <div id="chatMessages" style="flex: 1; overflow-y: auto; padding: 15px; background: #f8f9fa; border: 1px solid #ddd; border-radius: 5px; margin-bottom: 15px;">
                <div style="text-align: center; color: #666;">Загрузка истории...</div>
            </div>
            <div class="chat-input" style="display: flex; gap: 10px;">
                <textarea id="chatInput" class="form-control" placeholder="Введите сообщение..." style="flex: 1; height: 60px; resize: none;"></textarea>
                <button onclick="sendChatMessage()" class="btn btn-primary" style="height: 60px;">Отправить</button>
            </div>
        </div>
    `;

    const modal = document.getElementById('replySupportModal');
    const title = modal.querySelector('h3');
    const actions = modal.querySelector('.modal-actions');

    title.textContent = `Чат с ${userName} (#${ticketId})`;
    actions.innerHTML = `
        <button onclick="resolveTicket(${ticketId})" class="btn btn-success">Решено</button>
        <button onclick="closeChat()" class="btn btn-secondary">Закрыть</button>
    `;

    showModal('replySupportModal');

    await loadChatHistory();
    chatPollInterval = setInterval(loadChatHistory, 3000);
}

async function closeChat() {
    if (chatPollInterval) {
        clearInterval(chatPollInterval);
        chatPollInterval = null;
    }
    currentTicketId = null;
    hideModal('replySupportModal');
    loadSupportMessages();
}

async function loadChatHistory() {
    if (!currentTicketId) return;

    try {
        const messages = await apiRequest(`/support/${currentTicketId}/history`);
        const chatDiv = document.getElementById('chatMessages');

        if (!chatDiv) return;

        if (messages.length === 0) {
            chatDiv.innerHTML = '<div style="text-align: center; color: #666;">История сообщений пуста</div>';
            return;
        }

        const html = messages.map(msg => {
            const isUser = msg.sender === 'user';
            const align = isUser ? 'left' : 'right';
            const bg = isUser ? '#fff' : '#dcf8c6';
            const time = new Date(msg.created_at).toLocaleTimeString('ru-RU', {hour: '2-digit', minute:'2-digit'});

            return `
                <div style="display: flex; justify-content: ${isUser ? 'flex-start' : 'flex-end'}; margin-bottom: 10px;">
                    <div style="max-width: 70%; background: ${bg}; padding: 8px 12px; border-radius: 10px; box-shadow: 0 1px 2px rgba(0,0,0,0.1);">
                        <div style="font-weight: bold; font-size: 0.8em; color: #666; margin-bottom: 2px;">
                            ${isUser ? 'Пользователь' : 'Вы'}
                        </div>
                        <div style="word-wrap: break-word;">${msg.message}</div>
                        <div style="text-align: right; font-size: 0.7em; color: #999; margin-top: 4px;">${time}</div>
                    </div>
                </div>
            `;
        }).join('');

        const isAtBottom = chatDiv.scrollHeight - chatDiv.scrollTop <= chatDiv.clientHeight + 100;

        chatDiv.innerHTML = html;

        if (isAtBottom) {
            chatDiv.scrollTop = chatDiv.scrollHeight;
        }
    } catch (error) {
        console.error('Ошибка загрузки истории:', error);
    }
}

async function sendChatMessage() {
    const input = document.getElementById('chatInput');
    const message = input.value.trim();

    if (!message) return;

    try {
        input.value = '';
        await apiRequest(`/support/${currentTicketId}/send`, 'POST', { message });
        await loadChatHistory();
    } catch (error) {
        showAlert('Ошибка', 'Не удалось отправить сообщение', 'danger');
    }
}

async function resolveTicket(ticketId) {
    if (!confirm('Вы уверены, что хотите отметить это обращение как решённое?')) {
        return;
    }

    try {
        const result = await apiRequest(`/support/${ticketId}/resolve`, 'POST');

        if (result.success) {
            showAlert('Успех', 'Обращение закрыто', 'success');
            closeChat();
        } else {
            showAlert('Ошибка', result.error || 'Не удалось закрыть обращение', 'danger');
        }
    } catch (error) {
        showAlert('Ошибка', 'Не удалось выполнить действие', 'danger');
    }
}

async function showReplyModal(messageId) {

}

async function loadEsp32Status() {
    try {
        const status = await apiRequest('/esp32/status');

        const statusElement = document.getElementById('espStatus');
        statusElement.innerHTML = status.online ?
            '<span class="status-active">Онлайн</span>' :
            '<span class="status-expired">Офлайн</span>';

        document.getElementById('espDoor').textContent = status.isOpen ? 'Открыта' : 'Закрыта';
        document.getElementById('espCards').textContent = status.cards || 0;
        document.getElementById('espUptime').textContent = status.uptime || '--';

        updateLastUpdateTime();
    } catch (error) {
        console.error('Ошибка загрузки статуса ESP32:', error);
        const espStatus = document.getElementById('espStatus');
        if (espStatus) {
            espStatus.innerHTML = '<span class="status-expired">Ошибка</span>';
        }
    }
}

function showEndRentalModal(userId) {
    currentRentalId = userId;
    document.getElementById('endRentalModalBody').textContent =
        `Вы уверены, что хотите завершить аренду пользователя/аренды ID: ${userId}?\n\n` +
        `Система автоматически определит тип ID.`;
    showModal('endRentalModal');
}

function showEndRentalModalById(rentalId) {
    currentRentalId = rentalId;
    document.getElementById('endRentalModalBody').textContent =
        `Вы уверены, что хотите завершить аренду #${rentalId}?`;
    showModal('endRentalModal');
}

async function confirmEndRental() {
    if (!currentRentalId) {
        showAlert('Ошибка', 'ID аренды не найден', 'danger');
        hideModal('endRentalModal');
        return;
    }

    try {
        const result = await apiRequest(`/rental/end/${currentRentalId}`, 'POST');

        if (result.success) {
            showAlert('Успех', result.message || 'Аренда успешно завершена, пользователь уведомлён', 'success');

            await Promise.all([
                loadDashboard(),
                loadLockers(),
                loadRentals(),
                loadUsers(),
                loadLogs()
            ]);
        } else {
            showAlert('Ошибка', result.error || 'Неизвестная ошибка', 'danger');
        }
    } catch (error) {
        console.error('Ошибка завершения аренды:', error);
        showAlert('Ошибка', 'Не удалось завершить аренду. Проверьте консоль.', 'danger');
    }

    hideModal('endRentalModal');
    currentRentalId = null;
}

async function esp32Action(action) {
    try {
        const result = await apiRequest(`/esp32/action/${action}`, 'POST');

        if (result.success) {
            showAlert('Успех', result.message, 'success');
            await loadEsp32Status();
        } else {
            showAlert('Ошибка', result.error || 'Неизвестная ошибка', 'danger');
        }
    } catch (error) {
        showAlert('Ошибка', 'Не удалось выполнить действие', 'danger');
    }
}

async function showReplyModal(messageId) {
    currentSupportMessageId = messageId;

    try {
        const messages = await apiRequest('/support');
        const message = messages.find(m => m.id === messageId);

        if (!message) {
            showAlert('Ошибка', 'Сообщение не найдено', 'danger');
            return;
        }

        const modalBody = document.getElementById('replySupportModalBody');
        modalBody.innerHTML = `
            <div class="form-group">
                <label><strong>Пользователь:</strong> ${message.first_name} (@${message.username || 'нет'})</label>
                <label><strong>ID:</strong> ${message.personal_id}</label>
                <label><strong>Статус:</strong> ${message.status === 'new' ? 'Новое' : message.status === 'answered' ? 'Отвечено' : 'Решено'}</label>
                <label style="margin-top: 10px;"><strong>Сообщение пользователя:</strong></label>
                <div style="padding: 10px; background: #f8f9fa; border-radius: 3px; margin: 10px 0;">
                    ${message.message}
                </div>
            </div>
            ${message.admin_response ? `
                <div class="form-group">
                    <label><strong>Предыдущий ответ:</strong></label>
                    <div style="padding: 10px; background: #e9ecef; border-radius: 3px; margin: 10px 0;">
                        ${message.admin_response}
                    </div>
                </div>
            ` : ''}
            <div class="form-group">
                <label for="replyText"><strong>Ваш ответ:</strong></label>
                <textarea id="replyText" placeholder="Введите ваш ответ пользователю..."></textarea>
            </div>
        `;

        const modal = document.getElementById('replySupportModal');
        const title = modal.querySelector('h3');
        title.textContent = 'Ответ на обращение';

        const actions = modal.querySelector('.modal-actions');
        actions.innerHTML = `
            <button onclick="sendSupportReply()" class="btn btn-primary">Отправить ответ</button>
            <button onclick="hideModal('replySupportModal')" class="btn btn-secondary">Отмена</button>
        `;

        showModal('replySupportModal');
    } catch (error) {
        showAlert('Ошибка', 'Не удалось загрузить сообщение', 'danger');
    }
}

async function sendSupportReply() {
    const replyText = document.getElementById('replyText').value.trim();

    if (!replyText) {
        showAlert('Ошибка', 'Введите ответ', 'danger');
        return;
    }

    try {
        const result = await apiRequest(`/support/${currentSupportMessageId}/reply`, 'POST', {
            response: replyText
        });

        if (result.success) {
            showAlert('Успех', 'Ответ отправлен пользователю через Telegram', 'success');
            hideModal('replySupportModal');
            await loadSupportMessages();
        } else {
            showAlert('Ошибка', result.error || 'Неизвестная ошибка', 'danger');
        }
    } catch (error) {
        showAlert('Ошибка', 'Не удалось отправить ответ', 'danger');
    }
}

async function viewSupportMessage(messageId) {
    try {
        const messages = await apiRequest('/support');
        const message = messages.find(m => m.id === messageId);

        if (!message) {
            showAlert('Ошибка', 'Сообщение не найдено', 'danger');
            return;
        }

        const modalBody = document.getElementById('replySupportModalBody');
        let html = `
            <div class="form-group">
                <label><strong>Пользователь:</strong> ${message.first_name} (@${message.username || 'нет'})</label>
                <label><strong>ID:</strong> ${message.personal_id}</label>
                <label><strong>Статус:</strong> ${message.status === 'new' ? 'Новое' : message.status === 'answered' ? 'Отвечено' : 'Решено'}</label>
                <label><strong>Дата:</strong> ${new Date(message.created_at).toLocaleString('ru-RU')}</label>
                <label style="margin-top: 10px;"><strong>Сообщение:</strong></label>
                <div style="padding: 10px; background: #f8f9fa; border-radius: 3px; margin: 10px 0;">
                    ${message.message}
                </div>
            </div>
        `;

        if (message.admin_response) {
            html += `
                <div class="form-group">
                    <label><strong>Ответ администратора:</strong></label>
                    <div style="padding: 10px; background: #e9ecef; border-radius: 3px; margin: 10px 0;">
                        ${message.admin_response}
                    </div>
                    ${message.responded_at ? `<small style="color: #666;">Отправлено: ${new Date(message.responded_at).toLocaleString('ru-RU')}</small>` : ''}
                </div>
            `;
        }

        modalBody.innerHTML = html;

        const modal = document.getElementById('replySupportModal');
        const title = modal.querySelector('h3');
        const actions = modal.querySelector('.modal-actions');

        title.textContent = 'Просмотр обращения';
        actions.innerHTML = `
            <button onclick="hideModal('replySupportModal')" class="btn btn-secondary">Закрыть</button>
        `;

        showModal('replySupportModal');
    } catch (error) {
        showAlert('Ошибка', 'Не удалось загрузить сообщение', 'danger');
    }
}

async function resolveSupportMessage(messageId) {
    if (!confirm('Отметить обращение как решённое? Пользователь получит уведомление.')) {
        return;
    }

    try {
        const result = await apiRequest(`/support/${messageId}/resolve`, 'POST');

        if (result.success) {
            showAlert('Успех', 'Обращение отмечено как решённое, пользователь уведомлён', 'success');
            await loadSupportMessages();
        } else {
            showAlert('Ошибка', result.error || 'Неизвестная ошибка', 'danger');
        }
    } catch (error) {
        showAlert('Ошибка', 'Не удалось отметить обращение', 'danger');
    }
}

async function viewUserCards(userId, userName) {
    try {
        const cards = await apiRequest(`/user/cards/${userId}`);

        const modalBody = document.getElementById('replySupportModalBody');
        let html = `
            <div class="form-group">
                <h4>Карты пользователя: ${userName}</h4>
                <label><strong>ID пользователя:</strong> ${userId}</label>
                <label><strong>Всего карт:</strong> ${cards.length}</label>
            </div>
            <div style="max-height: 300px; overflow-y: auto;">
                <table style="width: 100%; border-collapse: collapse; margin-top: 10px;">
                    <thead>
                        <tr style="background-color: #f8f9fa;">
                            <th style="padding: 8px; border: 1px solid #ddd;">ID карты</th>
                            <th style="padding: 8px; border: 1px solid #ddd;">Шкаф</th>
                            <th style="padding: 8px; border: 1px solid #ddd;">Тип</th>
                            <th style="padding: 8px; border: 1px solid #ddd;">Дата регистрации</th>
                            <th style="padding: 8px; border: 1px solid #ddd;">Действия</th>
                        </tr>
                    </thead>
                    <tbody>
        `;

        if (cards.length === 0) {
            html += `
                <tr>
                    <td colspan="5" style="padding: 15px; text-align: center; color: #666; font-style: italic;">
                        Нет привязанных карт
                    </td>
                </tr>
            `;
        } else {
            cards.forEach(card => {
                const cardType = card.card_uid.startsWith('DEMO_') ? 'Виртуальная' : 'Физическая';
                const cardPreview = card.card_uid.length > 20 ? card.card_uid.substring(0, 20) + '...' : card.card_uid;
                const registerDate = new Date(card.registered_at);

                html += `
                    <tr>
                        <td style="padding: 8px; border: 1px solid #ddd; font-family: monospace;">${cardPreview}</td>
                        <td style="padding: 8px; border: 1px solid #ddd; text-align: center;">#${card.locker_number}</td>
                        <td style="padding: 8px; border: 1px solid #ddd;">${cardType}</td>
                        <td style="padding: 8px; border: 1px solid #ddd;">${registerDate.toLocaleDateString('ru-RU')}</td>
                        <td style="padding: 8px; border: 1px solid #ddd; text-align: center;">
                            ${card.card_uid.startsWith('DEMO_') ?
                                `<button class="btn btn-danger btn-sm" onclick="deleteCard('${card.card_uid}', ${userId})">Удалить</button>` :
                                `<button class="btn btn-secondary btn-sm" disabled>Удалить</button>`
                            }
                        </td>
                    </tr>
                `;
            });
        }

        html += `
                    </tbody>
                </table>
            </div>
        `;

        modalBody.innerHTML = html;

        const modal = document.getElementById('replySupportModal');
        const title = modal.querySelector('h3');
        const actions = modal.querySelector('.modal-actions');

        title.textContent = 'Карты пользователя';
        actions.innerHTML = `
            <button onclick="createDemoCard(${userId})" class="btn btn-primary">Создать демо-карту</button>
            <button onclick="hideModal('replySupportModal')" class="btn btn-secondary">Закрыть</button>
        `;

        showModal('replySupportModal');
    } catch (error) {
        showAlert('Ошибка', 'Не удалось загрузить карты пользователя', 'danger');
    }
}

async function createDemoCard(userId) {
    try {

        const users = await apiRequest('/users');
        const user = users.find(u => u.user_id === userId);

        if (!user) {
            showAlert('Ошибка', 'Пользователь не найден', 'danger');
            return;
        }

        if (!user.active_rentals) {
            showAlert('Ошибка', 'У пользователя нет активной аренды', 'danger');
            return;
        }

        const rentals = await apiRequest('/rentals/active');
        const userRental = rentals.find(r => r.user_id === userId);

        if (!userRental) {
            showAlert('Ошибка', 'Не удалось найти активную аренду', 'danger');
            return;
        }

        const lockerNumber = userRental.locker_number;

        const result = await apiRequest('/card/create', 'POST', {
            user_id: userId,
            locker_number: lockerNumber
        });

        if (result.success) {
            showAlert('Успех', `Демо-карта создана для шкафа #${lockerNumber}`, 'success');
            hideModal('replySupportModal');

            await loadUsers();
        } else {
            showAlert('Ошибка', result.error || 'Не удалось создать карту', 'danger');
        }
    } catch (error) {
        console.error('Ошибка создания демо-карты:', error);
        showAlert('Ошибка', 'Не удалось создать демо-карту', 'danger');
    }
}

async function deleteCard(cardUid, userId) {
    if (!confirm('Вы уверены, что хотите удалить эту карту?')) {
        return;
    }

    try {
        const result = await apiRequest(`/card/delete/${encodeURIComponent(cardUid)}`, 'POST');

        if (result.success) {
            showAlert('Успех', 'Карта удалена', 'success');

            await viewUserCards(userId, '');
        } else {
            showAlert('Ошибка', result.error || 'Не удалось удалить карту', 'danger');
        }
    } catch (error) {
        console.error('Ошибка удаления карты:', error);
        showAlert('Ошибка', 'Не удалось удалить карту', 'danger');
    }
}

async function loadLogs() {
    try {
        const logs = await apiRequest('/logs?limit=100');
        const logsDiv = document.getElementById('logsList');

        if (!logsDiv) return;

        if (logs.length === 0) {
            logsDiv.innerHTML = '<p style="color: #666; font-style: italic;">Нет логов</p>';
            return;
        }

        let html = '';
        logs.forEach(log => {

            const createdAt = new Date(log.created_at.replace(' ', 'T'));
            const timeAgo = getTimeAgo(createdAt);

            let parsed = {};
            try {
                parsed = JSON.parse(log.data);
            } catch (e) {
                parsed = { action: log.data };
            }

            let actionText = '';
            let author = parsed.admin || 'Система';

            if (log.action.includes('support_reply')) {
                actionText = parsed.user
                    ? `${author} ответил на обращение от ${parsed.user}`
                    : `${author} ответил на обращение`;
            } else if (log.action.includes('support_resolve')) {
                actionText = parsed.user
                    ? `${author} отметил обращение решённым (${parsed.user})`
                    : `${author} отметил обращение решённым`;
            } else if (log.action.includes('end_rental')) {
                if (parsed.user && parsed.locker_number) {
                    actionText = `${author} завершил аренду шкафа #${parsed.locker_number} у ${parsed.user}`;
                } else {
                    actionText = `${author} завершил аренду`;
                }
            } else if (log.action.includes('esp32')) {
                actionText = parsed.action
                    ? `${author} отправил команду ESP32: ${parsed.action}`
                    : `${author} отправил команду ESP32`;
            } else if (log.action.includes('view_lockers')) {
                actionText = `${author} просмотрел список шкафов`;
            } else if (log.action.includes('view_rentals')) {
                actionText = `${author} просмотрел активные аренды`;
            } else if (log.action.includes('view_users')) {
                actionText = `${author} просмотрел список пользователей`;
            } else if (log.action.includes('view_stats')) {
                actionText = `${author} просмотрел статистику`;
            } else if (log.action.includes('delete_card')) {
                actionText = parsed.card_uid
                    ? `${author} удалил карту ${parsed.card_uid}`
                    : `${author} удалил карту`;
            } else if (log.action.includes('create_card')) {
                actionText = parsed.card_uid
                    ? `${author} создал демо-карту для шкафа #${parsed.locker_number}`
                    : `${author} создал демо-карту`;
            } else {
                actionText = parsed.action || log.action;
            }

            html += `
                <div style="padding: 5px 0; border-bottom: 1px solid #eee;">
                    <strong>${actionText}</strong>
                    <span style="color: #666; font-size: 12px; float: right;">${timeAgo}</span>
                </div>
            `;
        });

        logsDiv.innerHTML = html;
        updateLastUpdateTime();
    } catch (error) {
        console.error('Ошибка загрузки логов:', error);
        const logsDiv = document.getElementById('logsList');
        if (logsDiv) {
            logsDiv.innerHTML = '<p style="color: #dc3545;">Ошибка загрузки логов. Проверьте консоль.</p>';
        }
    }
}

function getTimeAgo(date) {
    const now = new Date();
    const diff = now - date;

    const minutes = Math.floor(diff / (1000 * 60));
    if (minutes < 60) {
        return `${minutes} мин. назад`;
    }

    const hours = Math.floor(diff / (1000 * 60 * 60));
    if (hours < 24) {
        return `${hours} ч. назад`;
    }

    const days = Math.floor(diff / (1000 * 60 * 60 * 24));
    return `${days} дн. назад`;
}

function login(username, password) {
    const defaultAdmin = { username: 'admin', password: 'admin123' };
    if (username === defaultAdmin.username && password === defaultAdmin.password) {
        localStorage.setItem('current_user', JSON.stringify({
            username: username,
            isAdmin: true
        }));
        return true;
    }
    return false;
}

function logout() {
    localStorage.removeItem('current_user');
    showPage('loginPage');
}

function showPage(pageId) {
    document.querySelectorAll('.page').forEach(page => {
        page.classList.remove('active');
    });
    document.getElementById(pageId).classList.add('active');
}

function handleLogin(event) {
    if (event) event.preventDefault();

    const username = document.getElementById('username').value;
    const password = document.getElementById('password').value;

    if (login(username, password)) {
        showPage('mainPage');
        loadDashboard();
    } else {
        alert('Неверный логин или пароль');
    }
    return false;
}

document.addEventListener('DOMContentLoaded', function() {

    const currentUser = localStorage.getItem('current_user');
    if (currentUser) {
        showPage('mainPage');
        loadDashboard();

        setInterval(() => {
            const activeTab = document.querySelector('.tab-content.active');
            if (activeTab) {
                const tabId = activeTab.id;
                if (tabId === 'dashboardTab') loadDashboard();
                else if (tabId === 'lockersTab') loadLockers();
                else if (tabId === 'rentalsTab') loadRentals();
                else if (tabId === 'usersTab') loadUsers();
                else if (tabId === 'supportTab') loadSupportMessages();
                else if (tabId === 'logsTab') loadLogs();
                else if (tabId === 'esp32Tab') loadEsp32Status();
            }
        }, 30000);
    } else {
        showPage('loginPage');
    }

    const logoutBtn = document.getElementById('logoutBtn');
    if (logoutBtn) logoutBtn.addEventListener('click', logout);

    const refreshStatsBtn = document.getElementById('refreshStatsBtn');
    if (refreshStatsBtn) refreshStatsBtn.addEventListener('click', loadDashboard);

    document.querySelectorAll('.tab-btn').forEach(btn => {
        btn.addEventListener('click', function() {
            const tabName = this.getAttribute('data-tab');

            document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
            document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));

            this.classList.add('active');
            const tabContent = document.getElementById(tabName + 'Tab');
            if (tabContent) tabContent.classList.add('active');

            if (tabName === 'dashboard') loadDashboard();
            else if (tabName === 'lockers') loadLockers();
            else if (tabName === 'rentals') loadRentals();
            else if (tabName === 'users') loadUsers();
            else if (tabName === 'support') loadSupportMessages();
            else if (tabName === 'logs') loadLogs();
            else if (tabName === 'esp32') loadEsp32Status();
        });
    });

    window.addEventListener('click', function(e) {
        if (e.target.classList.contains('modal')) {
            e.target.style.display = 'none';
        }
    });

    document.addEventListener('keydown', function(e) {
        if (e.key === 'Escape') {
            document.querySelectorAll('.modal').forEach(modal => {
                modal.style.display = 'none';
            });
        }
    });
});

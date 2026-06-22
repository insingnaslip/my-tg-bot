import telebot
import requests
import time
import os  # Добавили библиотеку для скрытия секретов

# Безопасно достаем токены из настроек сервера Bothost
TG_TOKEN = os.getenv("BOT_TOKEN")
GEMINI_TOKEN = os.getenv("GEMINI_TOKEN")

bot = telebot.TeleBot(TG_TOKEN)

# Настройки
SECRET_CODEWORD = "отчет 777" # Используем нижний регистр для проверки

# Хранилище данных в оперативной памяти (СБРАСЫВАЕТСЯ ПРИ ПЕРЕЗАПУСКЕ СКРИПТА)
user_states = {}
bot_logs = {}

def is_allowed_name(text):
    """Проверяет, содержит ли введенное имя разрешенные корни или формы."""
    text = text.lower().strip()
    allowed_roots = [
        'андрей', 'андрю', 'дрон', 'дюш',
        'саш', 'александр', 'сан', 'шур', 'алекс',
        'игор', 'гош', 'гарик',
        'даш', 'дарь', 'дарю',
        'оксан', 'ксю', 'ксен', 'ксан',
        'серг', 'сереж', 'серёж', 'серж', 'серый',
        'валентин', 'валя', 'валеч', 'валюш', 'валюх', 'валюн',
        'евген', 'жен', 'жек',
        'дмитр', 'дим', 'мит', 'димон',
        'кристин', 'крис', 'кристя',
        'павел', 'паш', 'павлик', 'павлуш', 'пашк' # Добавлен Павел
    ]
    return any(root in text for root in allowed_roots)

@bot.message_handler(commands=['start'])
def send_welcome(message):
    chat_id = message.chat.id
    user_states[chat_id] = 'waiting_for_name'
    bot.send_message(chat_id, "Здравствуйте. Укажите ваше имя для авторизации.")

@bot.message_handler(func=lambda message: user_states.get(message.chat.id) == 'waiting_for_name')
def check_name(message):
    chat_id = message.chat.id
    user_name = message.text.strip().title()
    
    if is_allowed_name(user_name):
        user_states[chat_id] = 'authorized'
        
        # Регистрируем пользователя в логах (в памяти)
        chat_id_str = str(chat_id)
        if chat_id_str not in bot_logs:
            bot_logs[chat_id_str] = {
                "name": user_name,
                "requests_count": 0,
                "queries": []
            }
            
        bot.send_message(chat_id, "Доступ разрешен. Система готова к работе. Ожидаю ваш запрос.")
    else:
        bot.send_message(chat_id, "В доступе отказано.")
        user_states.pop(chat_id, None)

def send_statistics(chat_id):
    """Формирует и отправляет статистику и тексты запросов прямо в чат."""
    if not bot_logs:
        bot.send_message(chat_id, "Статистика пока пуста. Запросов еще не было.")
        return

    # 1. Формируем краткую сводку
    summary = "📊 Сводка активности:\n\n"
    for cid, data in bot_logs.items():
        summary += f"👤 Пользователь: {data.get('name', 'Неизвестно')}\n"
        summary += f"🔢 Обращений: {data.get('requests_count', 0)}\n\n"
    
    bot.send_message(chat_id, summary)

    # 2. Формируем подробный отчет с текстами запросов
    details = "📝 Тексты запросов:\n\n"
    for cid, data in bot_logs.items():
        name = data.get('name', 'Неизвестно')
        queries = data.get('queries', [])
        
        if queries:
            details += f"--- {name} ---\n"
            for idx, q in enumerate(queries, 1):
                details += f"{idx}. {q}\n"
            details += "\n"

    # 3. Отправляем подробный отчет, защищаясь от лимита в 4096 символов
    max_length = 4000
    if len(details) > max_length:
        for x in range(0, len(details), max_length):
            bot.send_message(chat_id, details[x:x+max_length])
    else:
        bot.send_message(chat_id, details)

@bot.message_handler(func=lambda message: user_states.get(message.chat.id) == 'authorized')
def handle_authorized_messages(message):
    chat_id = message.chat.id
    prompt = message.text
    chat_id_str = str(chat_id)
    
    # 1. Проверяем на кодовое слово (вызов отчета) с защитой от опечаток и регистра
    normalized_prompt = prompt.lower().strip().replace('ё', 'е')
    if normalized_prompt == SECRET_CODEWORD:
        send_statistics(chat_id)
        return

    # 2. Логируем обычный запрос пользователя
    if chat_id_str in bot_logs:
        bot_logs[chat_id_str]["requests_count"] += 1
        bot_logs[chat_id_str]["queries"].append(prompt)
    
    # 3. Отправляем запрос в нейросеть
    bot.send_chat_action(chat_id, 'typing')
    reply = ask_gemini(prompt)
    
    # Режем ответ на куски, если он длиннее 4000 символов (лимит Telegram)
    max_length = 4000
    if len(reply) > max_length:
        for x in range(0, len(reply), max_length):
            bot.send_message(chat_id, reply[x:x+max_length])
    else:
        bot.send_message(chat_id, reply)

@bot.message_handler(func=lambda message: user_states.get(message.chat.id) not in ['waiting_for_name', 'authorized'])
def handle_unauthorized(message):
    bot.send_message(message.chat.id, "Для начала работы введите команду /start.")

def ask_gemini(prompt, retries=3):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_TOKEN}"
    headers = {"Content-Type": "application/json"}
    payload = {
        "contents": [{"parts": [{"text": prompt}]}]
    }
    
    for attempt in range(retries):
        try:
            response = requests.post(url, headers=headers, json=payload)
            if response.status_code == 200:
                data = response.json()
                return data['candidates'][0]['content']['parts'][0]['text']
            elif response.status_code == 503:
                if attempt < retries - 1:
                    time.sleep(2)
                    continue
                else:
                    return "Ошибка 503: Серверы Google временно перегружены. Пожалуйста, повторите запрос через несколько минут."
            else:
                return f"Ошибка API.\nКод: {response.status_code}\nПодробности: {response.text}"
        except Exception as e:
            return f"Ошибка соединения с сервером: {e}"

if __name__ == "__main__":
    print("Система запущена и готова к работе.")
    bot.infinity_polling()

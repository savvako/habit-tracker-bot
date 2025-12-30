from aiogram import Dispatcher, types
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile, ErrorEvent
from database import add_habit, track_habit, get_user_habits, get_habit_progress, get_all_habits_stats
from visualizer import generate_stats_plot
from states import AddHabit
import logging
import os
import sqlite3

from datetime import datetime, timedelta
from aiogram.exceptions import TelegramBadRequest

logger = logging.getLogger(__name__)

# Количество привычек на одной странице
HABITS_PER_PAGE = 5

def create_paginated_keyboard(habits, page, action):
    """Создание клавиатуры для привычек."""
    start_idx = page * HABITS_PER_PAGE
    end_idx = start_idx + HABITS_PER_PAGE
    paginated_habits = habits[start_idx:end_idx]

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=habit, callback_data=f'{action}_{habit}')]
        for habit in paginated_habits
    ])

    nav_buttons = []
    if start_idx > 0:
        nav_buttons.append(InlineKeyboardButton(text="⬅ Назад", callback_data=f'page_{action}_{page-1}'))
    if end_idx < len(habits):
        nav_buttons.append(InlineKeyboardButton(text="Далее ➡", callback_data=f'page_{action}_{page+1}'))
    if nav_buttons:
        keyboard.inline_keyboard.append(nav_buttons)

    return keyboard

class ReminderStates(StatesGroup):
    waiting_for_habit = State()
    waiting_for_time = State()
    waiting_for_days = State()

def setup_handlers(dp: Dispatcher):
    """Настройка всех обработчиков команд и callback-запросов."""

    @dp.message(CommandStart())
    async def start_command(message: types.Message):
        """Обработчик команды /start."""
        await message.reply('Привет! Я бот для трекинга привычек. Какие команды я могу выполнить:\n'
                            '\n'
                            '<b>Основные:</b>\n'
                            '/add - Добавить новую привычку\n'
                            '/track - Отметить выполнение сегодня\n'
                            '/delete - Удалить привычку\n'
                            '\n'
                            '<b>Статистика:</b>\n'
                            '/progress - Показать прогресс по конкретной привычке\n'
                            '/stats - Показать статистику за неделю/месяц\n'
                            '/calendar - Календарь выполнения\n'
                            '\n'
                            '<b>Дополнительные возможности:</b>\n'
                            '/cancel - Отменить текущее действие\n'
                            '/help - Помощь по командам')
        logger.info(f"User {message.from_user.id} started bot.")

    @dp.message(Command('help'))
    async def help_command(message: types.Message):
        """Обработчик команды /help."""
        help_text = """
    <b>Доступные команды:</b>

    <b>Основные:</b>
    /start - Запустить бота
    /add - Добавить новую привычку
    /track - Отметить выполнение сегодня
    /delete - Удалить привычку

    <b>Аналитика:</b>
    /progress - Прогресс по конкретной привычке
    /stats - График статистики (неделя/месяц)
    /calendar - Календарь выполнения

    <b>Дополнительные возможности:</b>
    /cancel - Отменить текущее действие
    /help - Эта справка

    💡 <i>Используйте меню под строкой ввода для быстрого доступа к командам!</i>
    """
        await message.reply(help_text, parse_mode='HTML')
        logger.info(f"User {message.from_user.id} requested help.")

    @dp.message(Command('add'))
    async def add_habit_command(message: types.Message, state: FSMContext):
        """Обработчик команды /add для начала ввода привычки."""
        await message.reply('Введи название привычки (или /cancel для отмены):')
        await state.set_state(AddHabit.waiting_for_habit)
        logger.info(f"User {message.from_user.id} started adding habit.")

    @dp.message(AddHabit.waiting_for_habit)
    async def process_habit_input(message: types.Message, state: FSMContext):
        """Обработчик ввода названия привычки."""
        if message.text.startswith('/cancel'):
            await state.clear()
            await message.reply('Добавление привычки отменено.')
            logger.info(f"User {message.from_user.id} cancelled adding habit.")
            return

        habit = message.text.strip()
        if not habit:
            await message.reply('Название привычки не может быть пустым. Попробуй снова или /cancel.')
            return

        if add_habit(message.from_user.id, habit):
            await message.reply(f'Привычка "{habit}" добавлена!')
            logger.info(f"Habit '{habit}' added for user {message.from_user.id}.")
        else:
            await message.reply('Ошибка при добавлении привычки. Попробуй снова.')

        await state.clear()

    @dp.message(Command('cancel'))
    async def cancel_command(message: types.Message, state: FSMContext):
        """Обработчик команды /cancel."""
        await state.clear()
        await message.reply('Действие отменено.')
        logger.info(f"User {message.from_user.id} cancelled action.")

    @dp.message(Command('track'))
    async def track_habit_command(message: types.Message):
        """Обработчик команды /track для выбора привычки."""
        habits = get_user_habits(message.from_user.id)
        if not habits:
            await message.reply('У тебя нет привычек. Добавь их с помощью /add!')
            return

        keyboard = create_paginated_keyboard(habits, page=0, action='track')
        await message.reply('Выбери привычку для отметки:', reply_markup=keyboard)
        logger.info(f"User {message.from_user.id} requested track habits.")

    @dp.callback_query(lambda c: c.data.startswith('track_'))
    async def process_track_callback(callback: types.CallbackQuery):
        """Обработчик callback-запроса для отметки выполнения."""
        habit = callback.data.replace('track_', '')
        if track_habit(callback.from_user.id, habit):
            await callback.message.reply(f'Привычка "{habit}" отмечена как выполненная!')
            logger.info(f"Habit '{habit}' tracked for user {callback.from_user.id}.")
        else:
            await callback.message.reply('Ошибка при отметке привычки. Попробуй снова.')
        await callback.answer()

    @dp.message(Command('progress'))
    async def show_progress_command(message: types.Message):
        """Обработчик команды /progress для выбора привычки."""
        habits = get_user_habits(message.from_user.id)
        if not habits:
            await message.reply('У тебя нет привычек. Добавь их с помощью /add!')
            return

        keyboard = create_paginated_keyboard(habits, page=0, action='progress')
        await message.reply('Выбери привычку для просмотра прогресса:', reply_markup=keyboard)
        logger.info(f"User {message.from_user.id} requested progress.")

    @dp.callback_query(lambda c: c.data.startswith('progress_'))
    async def process_progress_callback(callback: types.CallbackQuery):
        """Обработчик callback-запроса для показа прогресса."""
        habit = callback.data.replace('progress_', '')
        data = get_habit_progress(callback.from_user.id, habit)

        if not data:
            await callback.message.reply(f'Нет данных для "{habit}" за последнюю неделю.')
            return

        completed = sum(row[1] for row in data)
        progress = completed / len(data) * 100
        await callback.message.reply(f'Прогресс для "{habit}": {progress:.1f}% выполнено за неделю.')
        logger.info(f"Progress for habit '{habit}' shown for user {callback.from_user.id}.")
        await callback.answer()

    @dp.callback_query(lambda c: c.data.startswith('page_'))
    async def process_page_callback(callback: types.CallbackQuery):
        """Обработчик пагинации для track и progress."""
        action, page = callback.data.split('_')[1], int(callback.data.split('_')[2])
        habits = get_user_habits(callback.from_user.id)

        keyboard = create_paginated_keyboard(habits, page, action)
        await callback.message.edit_reply_markup(reply_markup=keyboard)
        logger.info(f"User {callback.from_user.id} navigated to {action} page {page}.")
        await callback.answer()

    @dp.message(Command('stats'))
    async def show_stats_command(message: types.Message):
        """Обработчик команды /stats для выбора периода статистики."""
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Неделя", callback_data='stats_7')],
            [InlineKeyboardButton(text="Месяц", callback_data='stats_30')]
        ])
        await message.reply('Выбери период для статистики:', reply_markup=keyboard)
        logger.info(f"User {message.from_user.id} requested stats.")

    @dp.callback_query(lambda c: c.data.startswith('stats_'))
    async def process_stats_callback(callback: types.CallbackQuery):
        """Обработчик callback-запроса для показа статистики."""
        days = int(callback.data.replace('stats_', ''))
        data = get_all_habits_stats(callback.from_user.id, days=days)

        if not data:
            await callback.message.reply(f'Нет данных за последние {days} дней.')
            logger.info(f"No stats data for user {callback.from_user.id} for {days} days.")
            await callback.answer()
            return

        plot_file = generate_stats_plot(data, callback.from_user.id)
        if not plot_file or not os.path.exists(plot_file):
            logger.error(f"Failed to generate or find plot file for user {callback.from_user.id}: {plot_file}")
            await callback.message.reply('Ошибка при создании графика. Убедись, что данные доступны, и попробуй снова.')
            await callback.answer()
            return

        try:
            photo = FSInputFile(path=plot_file, filename=f'stats_{callback.from_user.id}.png')
            await callback.message.reply_photo(photo=photo, caption=f'Статистика за {days} дней')
            logger.info(f"Sent stats plot to user {callback.from_user.id}: {plot_file}")
        except Exception as e:
            logger.error(f"Failed to send plot for user {callback.from_user.id}: {e}")
            await callback.message.reply(f'Ошибка при отправке графика: {str(e)}. Попробуй снова.')
        finally:
            try:
                if os.path.exists(plot_file):
                    os.remove(plot_file)
                    logger.info(f"Deleted plot file: {plot_file}")
                else:
                    logger.warning(f"Plot file {plot_file} does not exist for deletion")
            except OSError as e:
                logger.error(f"Failed to delete plot file {plot_file}: {e}")
        await callback.answer()

    @dp.message(Command('calendar'))
    async def show_calendar_command(message: types.Message):
        """Показывает календарь выполнения за месяц."""
        import sqlite3

        user_id = message.from_user.id

        try:
            conn = sqlite3.connect('habits.db')
            cursor = conn.cursor()

            # Получаем привычки пользователя
            cursor.execute("SELECT DISTINCT habit FROM habits WHERE user_id = ? LIMIT 5", (user_id,))
            habits = [row[0] for row in cursor.fetchall()]

            if not habits:
                await message.reply("У тебя еще нет привычек. Добавь их с помощью /add!")
                return

            # Создаем клавиатуру для выбора привычки
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=habit, callback_data=f'calendar_{habit.replace(" ", "_")}')]
                for habit in habits
            ])

            await message.reply("Выбери привычку для просмотра календаря:", reply_markup=keyboard)

        except Exception as e:
            await message.reply(f"Ошибка: {str(e)}")
        finally:
            conn.close()

    @dp.callback_query(lambda c: c.data.startswith('calendar_'))
    async def show_habit_calendar(callback: types.CallbackQuery):
        """Показывает календарь выполнения конкретной привычки."""
        user_id = callback.from_user.id
        habit = callback.data.replace('calendar_', '').replace('_', ' ')

        try:
            # Пытаемся ответить Telegram, но не падаем если не получилось
            await callback.answer()
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                # Просто логируем и продолжаем - это не критично
                logger.warning(f"Ignored old callback query for habit {habit}")
            else:
                # Другие ошибки - пробрасываем дальше
                raise

        try:
            conn = sqlite3.connect('habits.db')
            cursor = conn.cursor()

            # Получаем данные за последние 30 дней
            month_ago = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')

            cursor.execute("""
                SELECT date, completed 
                FROM habits 
                WHERE user_id = ? AND habit = ? AND date >= ?
                ORDER BY date
            """, (user_id, habit, month_ago))

            data = cursor.fetchall()

            if not data:
                # Отправляем новое сообщение вместо редактирования старого
                await callback.message.reply(f"Нет данных для привычки '{habit}' за последний месяц.")
                return

            # Создаем календарь
            calendar_text = f"<b>Календарь выполнения: {habit}</b>\n\n"

            # Создаем словарь для быстрого поиска по датам
            date_dict = {date_str: completed for date_str, completed in data}

            # Начинаем с первого дня месяца назад
            start_date = datetime.now() - timedelta(days=30)
            calendar_days = []

            # Собираем все даты за период
            for i in range(31):  # 30 дней + сегодня
                current_date = start_date + timedelta(days=i)
                date_str = current_date.strftime('%Y-%m-%d')

                # Получаем статус выполнения
                if date_str in date_dict:
                    status = "✅" if date_dict[date_str] == 1 else "❌"
                else:
                    status = "➖"  # Нет данных

                calendar_days.append({
                    'date': current_date,
                    'day': current_date.day,
                    'weekday': current_date.strftime('%a')[0],  # Первая буква дня недели
                    'status': status
                })

            # Формируем календарь по неделям
            week_header = "Пн Вт Ср Чт Пт Сб Вс\n"
            calendar_text += f"<code>{week_header}</code>"

            current_week = []
            for day_info in calendar_days:
                # Начинаем новую неделю с понедельника
                if day_info['date'].weekday() == 0 and current_week:
                    # Завершаем предыдущую неделю
                    week_str = " ".join([f"{day['status']}" for day in current_week])
                    calendar_text += f"<code>{week_str}</code>\n"
                    current_week = []

                current_week.append(day_info)

                # Если неделя заполнена или это последний день
                if len(current_week) == 7 or day_info == calendar_days[-1]:
                    week_str = " ".join([f"{day['status']}" for day in current_week])
                    # Добавляем недостающие дни в последней неделе
                    if len(current_week) < 7:
                        week_str += " " + "   " * (7 - len(current_week))
                    calendar_text += f"<code>{week_str}</code>\n"

            # Статистика за месяц
            total_days = len(data)
            completed_days = sum(1 for _, completed in data if completed == 1)
            percentage = (completed_days / total_days * 100) if total_days > 0 else 0

            calendar_text += f"\n<b>Статистика:</b>\n"
            calendar_text += f"Выполнено: {completed_days}/{total_days} дней\n"
            calendar_text += f"Процент: {percentage:.1f}%\n"

            # Убираем расчет стриков (так как вы их удалили)
            # или оставляем простой расчет

            # Текущий стрик (базовый расчет)
            today = datetime.now().strftime('%Y-%m-%d')
            streak = 0
            # Идем назад от сегодняшнего дня
            for i in range(30):
                check_date = (datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d')
                if check_date in date_dict and date_dict[check_date] == 1:
                    streak += 1
                else:
                    break

            if streak > 0:
                calendar_text += f"🔥 Сейчас: {streak} день(дней) подряд"

            await callback.message.reply(calendar_text, parse_mode='HTML')

        except Exception as e:
            await callback.message.reply(f"Ошибка: {str(e)}")
        finally:
            conn.close()

    @dp.message(Command('delete'))
    async def delete_habit_command(message: types.Message):
        """Обработчик команды /delete для выбора привычки."""
        habits = get_user_habits(message.from_user.id)
        if not habits:
            await message.reply('У тебя нет привычек для удаления.')
            return

        keyboard = create_paginated_keyboard(habits, page=0, action='delete')
        await message.reply('Выбери привычку для удаления:', reply_markup=keyboard)
        logger.info(f"User {message.from_user.id} requested delete habits.")

    @dp.callback_query(lambda c: c.data.startswith('delete_'))
    async def process_delete_callback(callback: types.CallbackQuery):
        """Обработчик callback-запроса для подтверждения удаления."""
        habit = callback.data.replace('delete_', '')
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Подтвердить", callback_data=f'confirm_delete_{habit}')],
            [InlineKeyboardButton(text="Отмена", callback_data='cancel_delete')]
        ])
        await callback.message.reply(f'Точно удалить привычку "{habit}"?', reply_markup=keyboard)
        logger.info(f"User {callback.from_user.id} requested to confirm deletion of '{habit}'.")
        await callback.answer()

    @dp.callback_query(lambda c: c.data.startswith('confirm_delete_'))
    async def confirm_delete_callback(callback: types.CallbackQuery):
        """Обработчик подтверждения удаления привычки."""
        habit = callback.data.replace('confirm_delete_', '')
        try:
            conn = sqlite3.connect('habits.db')
            c = conn.cursor()
            # Проверяем, существует ли привычка
            c.execute('SELECT COUNT(*) FROM habits WHERE user_id = ? AND habit = ?',
                      (callback.from_user.id, habit))
            if c.fetchone()[0] == 0:
                await callback.message.reply(f'Привычка "{habit}" не найдена.')
                logger.warning(f"Habit '{habit}' not found for user {callback.from_user.id}.")
                conn.close()
                await callback.answer()
                return

            # Удаляем привычку
            c.execute('DELETE FROM habits WHERE user_id = ? AND habit = ?',
                      (callback.from_user.id, habit))
            conn.commit()
            await callback.message.reply(f'Привычка "{habit}" удалена.')
            logger.info(f"Habit '{habit}' deleted for user {callback.from_user.id}.")
        except sqlite3.Error as e:
            logger.error(f"Failed to delete habit '{habit}' for user {callback.from_user.id}: {e}")
            await callback.message.reply(f'Ошибка при удалении привычки "{habit}": {str(e)}. Попробуй снова.')
        finally:
            conn.close()
        await callback.answer()

    @dp.callback_query(lambda c: c.data == 'cancel_delete')
    async def cancel_delete_callback(callback: types.CallbackQuery):
        """Обработчик отмены удаления."""
        await callback.message.reply('Удаление отменено.')
        logger.info(f"User {callback.from_user.id} cancelled deletion.")
        await callback.answer()

    @dp.message(Command('reminders'))
    async def reminders_command(message: types.Message):
        """Показывает меню управления напоминаниями."""
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➕ Добавить напоминание", callback_data='add_reminder')],
            [InlineKeyboardButton(text="📋 Мои напоминания", callback_data='list_reminders')],
            [InlineKeyboardButton(text="⚙️ Управление", callback_data='manage_reminders')]
        ])

        await message.reply(
            "<b>Управление напоминаниями</b>\n\n"
            "Здесь ты можешь настроить напоминания о своих привычках.\n"
            "Бот будет отправлять уведомления в указанное время.",
            reply_markup=keyboard,
            parse_mode='HTML'
        )

    @dp.callback_query(lambda c: c.data == 'add_reminder')
    async def start_add_reminder(callback: types.CallbackQuery, state: FSMContext):
        """Начинает процесс добавления напоминания."""
        from database import get_user_habits

        habits = get_user_habits(callback.from_user.id)
        if not habits:
            await callback.message.reply(
                "У тебя еще нет привычек. Сначала добавь привычки командой /add"
            )
            await callback.answer()
            return

        # Создаем клавиатуру с привычками
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=habit, callback_data=f'rem_habit_{habit.replace(" ", "_")}')]
            for habit in habits
        ])

        await callback.message.reply(
            "Выбери привычку для напоминания:",
            reply_markup=keyboard
        )
        await callback.answer()

    @dp.callback_query(lambda c: c.data.startswith('rem_habit_'))
    async def select_reminder_habit(callback: types.CallbackQuery, state: FSMContext):
        """Обрабатывает выбор привычки для напоминания."""
        habit = callback.data.replace('rem_habit_', '').replace('_', ' ')

        await state.update_data(habit=habit)
        await state.set_state(ReminderStates.waiting_for_time)

        await callback.message.reply(
            f"Отлично! Привычка: <b>{habit}</b>\n\n"
            "Теперь укажи время напоминания в формате <b>ЧЧ:ММ</b>\n"
            "Например: <code>09:00</code> или <code>21:30</code>",
            parse_mode='HTML'
        )
        await callback.answer()

    @dp.message(ReminderStates.waiting_for_time)
    async def process_reminder_time(message: types.Message, state: FSMContext):
        """Обрабатывает ввод времени для напоминания."""
        time_str = message.text.strip()

        # Валидация формата времени
        try:
            hour, minute = map(int, time_str.split(':'))
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                raise ValueError

            await state.update_data(time=time_str)
            await state.set_state(ReminderStates.waiting_for_days)

            # Клавиатура для выбора дней недели
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(text="Пн", callback_data='day_1'),
                    InlineKeyboardButton(text="Вт", callback_data='day_2'),
                    InlineKeyboardButton(text="Ср", callback_data='day_3'),
                    InlineKeyboardButton(text="Чт", callback_data='day_4'),
                    InlineKeyboardButton(text="Пт", callback_data='day_5'),
                    InlineKeyboardButton(text="Сб", callback_data='day_6'),
                    InlineKeyboardButton(text="Вс", callback_data='day_7')
                ],
                [InlineKeyboardButton(text="✅ Готово", callback_data='days_done')]
            ])

            await message.reply(
                f"Время установлено: <b>{time_str}</b>\n\n"
                "Теперь выбери дни недели для напоминания "
                "(можно несколько, нажимай кнопки):",
                reply_markup=keyboard,
                parse_mode='HTML'
            )

        except:
            await message.reply(
                "Неверный формат времени. Используй <b>ЧЧ:ММ</b>\n"
                "Например: <code>09:00</code>",
                parse_mode='HTML'
            )

    @dp.callback_query(lambda c: c.data.startswith('day_'))
    async def select_reminder_day(callback: types.CallbackQuery, state: FSMContext):
        """Обрабатывает выбор дней недели."""
        day = callback.data.replace('day_', '')

        # Получаем текущий список дней из состояния
        data = await state.get_data()
        days = data.get('days', [])

        if day in days:
            days.remove(day)  # Снимаем выбор
            await callback.answer(f"День {day} убран")
        else:
            days.append(day)  # Добавляем день
            await callback.answer(f"День {day} добавлен")

        await state.update_data(days=days)

        # Обновляем сообщение с текущим выбором
        days_map = {'1': 'Пн', '2': 'Вт', '3': 'Ср', '4': 'Чт',
                    '5': 'Пт', '6': 'Сб', '7': 'Вс'}
        selected = ', '.join(days_map.get(d, d) for d in sorted(days))

        await callback.message.edit_text(
            f"Выбранные дни: <b>{selected if selected else 'нет'}</b>\n\n"
            "Нажимай на кнопки дней для выбора/снятия, "
            "затем нажми '✅ Готово'",
            reply_markup=callback.message.reply_markup,
            parse_mode='HTML'
        )

    @dp.callback_query(lambda c: c.data == 'days_done')
    async def finish_days_selection(callback: types.CallbackQuery, state: FSMContext):
        """Завершает выбор дней и создает напоминание."""
        from reminders import add_reminder_to_db

        data = await state.get_data()

        if 'days' not in data or not data['days']:
            await callback.message.reply(
                "Нужно выбрать хотя бы один день недели. Попробуй снова."
            )
            await callback.answer()
            return

        # Создаем напоминание
        reminder_id = add_reminder_to_db(
            user_id=callback.from_user.id,
            habit=data['habit'],
            time_str=data['time'],
            days_list=sorted(data['days'])
        )

        if reminder_id:
            days_map = {'1': 'Пн', '2': 'Вт', '3': 'Ср', '4': 'Чт',
                        '5': 'Пт', '6': 'Сб', '7': 'Вс'}
            days_text = ', '.join(days_map.get(d, d) for d in sorted(data['days']))

            await callback.message.reply(
                f"✅ <b>Напоминание добавлено!</b>\n\n"
                f"Привычка: <b>{data['habit']}</b>\n"
                f"Время: <b>{data['time']}</b>\n"
                f"Дни: <b>{days_text}</b>\n\n"
                f"Бот будет напоминать тебе каждый день в указанное время.",
                parse_mode='HTML'
            )
        else:
            await callback.message.reply(
                "❌ Не удалось добавить напоминание. Попробуй позже."
            )

        await state.clear()
        await callback.answer()

    @dp.callback_query(lambda c: c.data == 'list_reminders')
    async def list_user_reminders(callback: types.CallbackQuery):
        """Показывает список напоминаний пользователя."""
        from reminders import get_user_reminders

        reminders = get_user_reminders(callback.from_user.id)

        if not reminders:
            await callback.message.reply(
                "У тебя пока нет настроенных напоминаний.\n"
                "Добавь их кнопкой '➕ Добавить напоминание'"
            )
            await callback.answer()
            return

        message_text = "📋 <b>Твои напоминания:</b>\n\n"

        for i, rem in enumerate(reminders, 1):
            status = "✅ Вкл" if rem['enabled'] else "❌ Выкл"
            message_text += (
                f"{i}. <b>{rem['habit']}</b>\n"
                f"   ⏰ {rem['time']} | {rem['days']} | {status}\n"
            )

        message_text += "\nИспользуй /reminders для управления."

        await callback.message.reply(message_text, parse_mode='HTML')
        await callback.answer()

    # Обработчики для кнопок в напоминаниях
    @dp.callback_query(lambda c: c.data.startswith('reminder_done_'))
    async def reminder_done(callback: types.CallbackQuery):
        """Обработка нажатия 'Выполнил' в напоминании."""
        habit = callback.data.replace('reminder_done_', '')

        await callback.message.reply(
            f"Отлично! Не забудь отметить выполнение привычки <b>{habit}</b> "
            f"командой /track в течение дня!",
            parse_mode='HTML'
        )
        await callback.answer()

    @dp.callback_query(lambda c: c.data.startswith('reminder_snooze_'))
    async def reminder_snooze(callback: types.CallbackQuery):
        """Откладывает напоминание на 30 минут."""
        habit = callback.data.replace('reminder_snooze_', '')

        await callback.message.reply(
            f"Хорошо, напомню о привычке <b>{habit}</b> через 30 минут!",
            parse_mode='HTML'
        )
        await callback.answer()

    @dp.callback_query(lambda c: c.data == 'manage_reminders')
    async def manage_reminders_menu(callback: types.CallbackQuery):
        """Меню управления напоминаниями."""
        from reminders import get_user_reminders

        reminders = get_user_reminders(callback.from_user.id)

        if not reminders:
            await callback.message.reply(
                "У тебя пока нет напоминаний для управления.\n"
                "Добавь их кнопкой '➕ Добавить напоминание'"
            )
            await callback.answer()
            return

        # Создаем клавиатуру с напоминаниями для управления
        keyboard_buttons = []

        for rem in reminders:
            status = "✅" if rem['enabled'] else "❌"
            button_text = f"{status} {rem['habit']} - {rem['time']}"
            callback_data = f"manage_rem_{rem['id']}"

            keyboard_buttons.append([InlineKeyboardButton(
                text=button_text,
                callback_data=callback_data
            )])

        # Добавляем кнопку "Назад"
        keyboard_buttons.append([
            InlineKeyboardButton(text="⬅️ Назад", callback_data='back_to_reminders')
        ])

        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)

        await callback.message.edit_text(
            "⚙️ <b>Управление напоминаниями</b>\n\n"
            "Выбери напоминание для управления:",
            reply_markup=keyboard,
            parse_mode='HTML'
        )
        await callback.answer()

    @dp.callback_query(lambda c: c.data.startswith('manage_rem_'))
    async def manage_specific_reminder(callback: types.CallbackQuery):
        """Управление конкретным напоминанием."""
        rem_id = int(callback.data.replace('manage_rem_', ''))

        from reminders import get_user_reminders

        # Находим это напоминание
        reminders = get_user_reminders(callback.from_user.id)
        target_reminder = None

        for rem in reminders:
            if rem['id'] == rem_id:
                target_reminder = rem
                break

        if not target_reminder:
            await callback.message.reply("Напоминание не найдено.")
            await callback.answer()
            return

        # Создаем клавиатуру действий
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="❌ Удалить" if target_reminder['enabled'] else "✅ Включить",
                    callback_data=f"rem_toggle_{rem_id}"
                ),
                InlineKeyboardButton(
                    text="✏️ Изменить",
                    callback_data=f"rem_edit_{rem_id}"
                )
            ],
            [InlineKeyboardButton(text="🔙 Назад", callback_data='manage_reminders')]
        ])

        status = "✅ Включено" if target_reminder['enabled'] else "❌ Выключено"

        await callback.message.edit_text(
            f"⚙️ <b>Управление напоминанием</b>\n\n"
            f"Привычка: <b>{target_reminder['habit']}</b>\n"
            f"Время: <b>{target_reminder['time']}</b>\n"
            f"Дни: <b>{target_reminder['days']}</b>\n"
            f"Статус: <b>{status}</b>\n\n"
            f"Выбери действие:",
            reply_markup=keyboard,
            parse_mode='HTML'
        )
        await callback.answer()

    @dp.callback_query(lambda c: c.data.startswith('rem_toggle_'))
    async def toggle_reminder(callback: types.CallbackQuery):
        """Включение/выключение напоминания."""
        rem_id = int(callback.data.replace('rem_toggle_', ''))

        try:
            from reminders import delete_reminder
            # Пока просто удаляем (позже добавим переключение)
            if delete_reminder(rem_id):
                await callback.message.edit_text(
                    "✅ Напоминание удалено!",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="⬅️ Назад", callback_data='manage_reminders')]
                    ])
                )
            else:
                await callback.message.edit_text(
                    "❌ Не удалось удалить напоминание.",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="⬅️ Назад", callback_data='manage_reminders')]
                    ])
                )
        except Exception as e:
            logger.error(f"Error toggling reminder {rem_id}: {e}")
            await callback.message.reply("Произошла ошибка.")

        await callback.answer()

    from aiogram.fsm.state import State, StatesGroup

    # Добавим новое состояние для редактирования
    class EditReminderStates(StatesGroup):
        waiting_for_new_time = State()
        waiting_for_new_days = State()

    @dp.callback_query(lambda c: c.data.startswith('rem_edit_'))
    async def start_edit_reminder(callback: types.CallbackQuery, state: FSMContext):
        """Начинает процесс редактирования напоминания."""
        rem_id = int(callback.data.replace('rem_edit_', ''))

        from reminders import get_user_reminders

        # Находим напоминание
        reminders = get_user_reminders(callback.from_user.id)
        target_reminder = None

        for rem in reminders:
            if rem['id'] == rem_id:
                target_reminder = rem
                break

        if not target_reminder:
            await callback.message.reply("Напоминание не найдено.")
            await callback.answer()
            return

        # Сохраняем данные в состояние
        await state.update_data(
            reminder_id=rem_id,
            habit=target_reminder['habit'],
            current_time=target_reminder['time'],
            current_days=target_reminder['days']
        )

        # Предлагаем что редактировать
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⏰ Изменить время", callback_data=f'edit_time_{rem_id}')],
            [InlineKeyboardButton(text="📅 Изменить дни", callback_data=f'edit_days_{rem_id}')],
            [InlineKeyboardButton(text="🔙 Назад", callback_data=f'manage_rem_{rem_id}')]
        ])

        await callback.message.edit_text(
            f"✏️ <b>Редактирование напоминания</b>\n\n"
            f"Привычка: <b>{target_reminder['habit']}</b>\n"
            f"Текущее время: <b>{target_reminder['time']}</b>\n"
            f"Текущие дни: <b>{target_reminder['days']}</b>\n\n"
            f"Что хочешь изменить?",
            reply_markup=keyboard,
            parse_mode='HTML'
        )
        await callback.answer()

    @dp.callback_query(lambda c: c.data.startswith('edit_time_'))
    async def edit_reminder_time(callback: types.CallbackQuery, state: FSMContext):
        """Запрашивает новое время для напоминания."""
        data = await state.get_data()

        await callback.message.edit_text(
            f"Текущее время: <b>{data['current_time']}</b>\n\n"
            f"Введи новое время в формате <b>ЧЧ:ММ</b>\n"
            f"Например: <code>09:00</code> или <code>21:30</code>\n\n"
            f"Или отправь /cancel для отмены.",
            parse_mode='HTML'
        )

        await state.set_state(EditReminderStates.waiting_for_new_time)
        await callback.answer()

    @dp.message(EditReminderStates.waiting_for_new_time)
    async def process_new_reminder_time(message: types.Message, state: FSMContext):
        """Обрабатывает ввод нового времени."""
        time_str = message.text.strip()

        # Валидация времени
        try:
            hour, minute = map(int, time_str.split(':'))
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                raise ValueError

            # Сохраняем новое время
            data = await state.get_data()
            data['new_time'] = time_str

            # Предлагаем изменить дни или сохранить
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="📅 Изменить дни", callback_data='edit_days_now')],
                [InlineKeyboardButton(text="💾 Сохранить изменения", callback_data='save_reminder_changes')],
                [InlineKeyboardButton(text="❌ Отмена", callback_data=f'manage_rem_{data["reminder_id"]}')]
            ])

            await message.reply(
                f"✅ Новое время установлено: <b>{time_str}</b>\n"
                f"(было: {data['current_time']})\n\n"
                f"Хочешь также изменить дни недели или сохранить изменения?",
                reply_markup=keyboard,
                parse_mode='HTML'
            )

            await state.update_data(new_time=time_str)

        except:
            await message.reply(
                "❌ Неверный формат времени. Используй <b>ЧЧ:ММ</b>\n"
                "Например: <code>09:00</code>\n\n"
                "Попробуй снова или отправь /cancel для отмены.",
                parse_mode='HTML'
            )

    @dp.callback_query(lambda c: c.data == 'edit_days_now')
    async def edit_reminder_days_now(callback: types.CallbackQuery, state: FSMContext):
        """Запрашивает новые дни недели."""
        data = await state.get_data()

        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="Пн", callback_data='new_day_1'),
                InlineKeyboardButton(text="Вт", callback_data='new_day_2'),
                InlineKeyboardButton(text="Ср", callback_data='new_day_3'),
                InlineKeyboardButton(text="Чт", callback_data='new_day_4'),
                InlineKeyboardButton(text="Пт", callback_data='new_day_5'),
                InlineKeyboardButton(text="Сб", callback_data='new_day_6'),
                InlineKeyboardButton(text="Вс", callback_data='new_day_7')
            ],
            [InlineKeyboardButton(text="✅ Готово", callback_data='new_days_done')],
            [InlineKeyboardButton(text="❌ Отмена", callback_data=f'manage_rem_{data["reminder_id"]}')]
        ])

        await callback.message.edit_text(
            f"📅 <b>Выбор дней недели</b>\n\n"
            f"Текущие дни: <b>{data['current_days']}</b>\n"
            f"Выбирай дни (можно несколько):",
            reply_markup=keyboard,
            parse_mode='HTML'
        )

        await state.set_state(EditReminderStates.waiting_for_new_days)
        await callback.answer()

    @dp.callback_query(lambda c: c.data.startswith('new_day_'))
    async def select_new_reminder_day(callback: types.CallbackQuery, state: FSMContext):
        """Обрабатывает выбор новых дней недели."""
        day = callback.data.replace('new_day_', '')

        try:
            # Получаем текущий список дней из состояния
            data = await state.get_data()
            new_days = data.get('new_days', [])

            if day in new_days:
                new_days.remove(day)  # Снимаем выбор
                action = "убрал"
            else:
                new_days.append(day)  # Добавляем день
                action = "добавил"

            await state.update_data(new_days=sorted(new_days))

            # Обновляем сообщение с текущим выбором
            days_map = {'1': 'Пн', '2': 'Вт', '3': 'Ср', '4': 'Чт',
                        '5': 'Пт', '6': 'Сб', '7': 'Вс'}
            selected = ', '.join(days_map.get(d, d) for d in sorted(new_days))

            # Получаем текущие дни для отображения
            current_days = data.get('current_days', '')

            await callback.message.edit_text(
                f"📅 <b>Выбор дней недели</b>\n\n"
                f"Текущие дни: <b>{current_days}</b>\n"
                f"Выбрано: <b>{selected if selected else 'нет'}</b>\n\n"
                f"Ты {action} {days_map.get(day, day)}\n"
                f"Нажимай на кнопки дней для выбора/снятия, "
                f"затем нажми '✅ Готово'",
                reply_markup=callback.message.reply_markup,
                parse_mode='HTML'
            )

            await callback.answer(f"{days_map.get(day, day)} - {action}")

        except Exception as e:
            logger.error(f"Error in select_new_reminder_day: {e}")
            await callback.answer("Ошибка, попробуй снова")

    @dp.callback_query(lambda c: c.data == 'new_days_done')
    async def finish_new_days_selection(callback: types.CallbackQuery, state: FSMContext):
        """Завершает выбор дней и показывает итог."""
        data = await state.get_data()

        new_days = data.get('new_days', [])
        if not new_days:
            await callback.answer("Нужно выбрать хотя бы один день!")
            return

        days_map = {'1': 'Пн', '2': 'Вт', '3': 'Ср', '4': 'Чт',
                    '5': 'Пн', '6': 'Сб', '7': 'Вс'}
        days_text = ', '.join(days_map.get(d, d) for d in sorted(new_days))

        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💾 Сохранить изменения", callback_data='save_reminder_changes')],
            [InlineKeyboardButton(text="❌ Отмена", callback_data=f'manage_rem_{data["reminder_id"]}')]
        ])

        summary = f"✅ Новые дни: <b>{days_text}</b>\n(было: {data['current_days']})"

        if 'new_time' in data:
            summary += f"\n⏰ Новое время: <b>{data['new_time']}</b>\n(было: {data['current_time']})"

        await callback.message.edit_text(
            f"✏️ <b>Итог изменений</b>\n\n{summary}\n\n"
            f"Сохраняем изменения?",
            reply_markup=keyboard,
            parse_mode='HTML'
        )
        await callback.answer()

    @dp.callback_query(lambda c: c.data == 'save_reminder_changes')
    async def save_reminder_changes(callback: types.CallbackQuery, state: FSMContext):
        """Сохраняет изменения напоминания."""
        from reminders import update_reminder

        data = await state.get_data()

        # Определяем что менять
        new_time = data.get('new_time', data['current_time'])
        new_days = data.get('new_days', [])

        if not new_days:
            # Если дни не меняли, используем текущие
            # Нужно преобразовать текст дней в список цифр
            days_map_rev = {'Пн': '1', 'Вт': '2', 'Ср': '3', 'Чт': '4',
                            'Пн': '5', 'Сб': '6', 'Вс': '7'}
            current_days_list = []
            for day_text in data['current_days'].split(', '):
                if day_text.strip() in days_map_rev:
                    current_days_list.append(days_map_rev[day_text.strip()])
            new_days = current_days_list

        # Обновляем напоминание
        success = update_reminder(
            reminder_id=data['reminder_id'],
            new_time=new_time,
            new_days=new_days
        )

        if success:
            days_map = {'1': 'Пн', '2': 'Вт', '3': 'Ср', '4': 'Чт',
                        '5': 'Пн', '6': 'Сб', '7': 'Вс'}
            days_text = ', '.join(days_map.get(d, d) for d in sorted(new_days))

            await callback.message.edit_text(
                f"✅ <b>Напоминание обновлено!</b>\n\n"
                f"Привычка: <b>{data['habit']}</b>\n"
                f"Время: <b>{new_time}</b>\n"
                f"Дни: <b>{days_text}</b>\n\n"
                f"Изменения вступят в силу с ближайшего напоминания.",
                parse_mode='HTML'
            )
        else:
            await callback.message.edit_text(
                "❌ Не удалось обновить напоминание. Попробуй позже."
            )

        await state.clear()
        await callback.answer()

    @dp.callback_query(lambda c: c.data.startswith('edit_days_'))
    async def edit_reminder_days(callback: types.CallbackQuery, state: FSMContext):
        """Запрашивает новые дни недели для редактирования."""
        rem_id = int(callback.data.replace('edit_days_', ''))

        # Получаем данные из состояния
        data = await state.get_data()

        if not data:
            await callback.answer("Ошибка: данные не найдены")
            return

        # Преобразуем текущие дни из текста в список цифр
        days_map_rev = {'Пн': '1', 'Вт': '2', 'Ср': '3', 'Чт': '4',
                        'Пт': '5', 'Сб': '6', 'Вс': '7'}

        current_days_list = []
        for day_text in data['current_days'].split(', '):
            day_text = day_text.strip()
            if day_text in days_map_rev:
                current_days_list.append(days_map_rev[day_text])

        # Сохраняем текущие дни как список для редактирования
        await state.update_data(current_days_list=current_days_list)

        # Создаем клавиатуру с текущим выбором
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="Пн", callback_data='new_day_1'),
                InlineKeyboardButton(text="Вт", callback_data='new_day_2'),
                InlineKeyboardButton(text="Ср", callback_data='new_day_3'),
                InlineKeyboardButton(text="Чт", callback_data='new_day_4'),
                InlineKeyboardButton(text="Пт", callback_data='new_day_5'),
                InlineKeyboardButton(text="Сб", callback_data='new_day_6'),
                InlineKeyboardButton(text="Вс", callback_data='new_day_7')
            ],
            [InlineKeyboardButton(text="✅ Готово", callback_data='new_days_done')],
            [InlineKeyboardButton(text="❌ Отмена", callback_data=f'manage_rem_{rem_id}')]
        ])

        # Помечаем уже выбранные дни
        selected_days = data.get('new_days', current_days_list)

        # Отправляем сообщение
        days_map = {'1': 'Пн', '2': 'Вт', '3': 'Ср', '4': 'Чт',
                    '5': 'Пн', '6': 'Сб', '7': 'Вс'}
        selected_text = ', '.join(days_map.get(d, d) for d in sorted(selected_days))

        await callback.message.edit_text(
            f"📅 <b>Выбор дней недели</b>\n\n"
            f"Текущие дни: <b>{data['current_days']}</b>\n"
            f"Выбрано: <b>{selected_text}</b>\n\n"
            f"Нажимай на кнопки дней для выбора/снятия, "
            f"затем нажми '✅ Готово'",
            reply_markup=keyboard,
            parse_mode='HTML'
        )

        # Инициализируем новые дни если их нет
        if 'new_days' not in data:
            await state.update_data(new_days=selected_days)

        await state.set_state(EditReminderStates.waiting_for_new_days)
        await callback.answer()

    @dp.callback_query(lambda c: c.data.startswith('cancel_edit_'))
    async def cancel_edit_reminder(callback: types.CallbackQuery, state: FSMContext):
        """Отменяет редактирование напоминания."""
        rem_id = int(callback.data.replace('cancel_edit_', ''))

        await state.clear()

        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⏰ Изменить время", callback_data=f'edit_time_{rem_id}')],
            [InlineKeyboardButton(text="📅 Изменить дни", callback_data=f'edit_days_{rem_id}')],
            [InlineKeyboardButton(text="🔙 Назад", callback_data=f'manage_rem_{rem_id}')]
        ])

        await callback.message.edit_text(
            "✏️ <b>Редактирование отменено</b>\n\n"
            "Что хочешь изменить?",
            reply_markup=keyboard,
            parse_mode='HTML'
        )
        await callback.answer()

    @dp.callback_query(lambda c: c.data == 'back_to_reminders')
    async def back_to_reminders(callback: types.CallbackQuery):
        """Возврат в главное меню напоминаний."""

    @dp.errors()
    async def error_handler(event: ErrorEvent):
        """Глобальный обработчик ошибок."""
        error_message = str(event.exception)

        # Игнорируем ошибку "query is too old"
        if "query is too old" in error_message:
            logger.warning(f"Ignored old query error: {error_message}")
            return

        # Для всех других ошибок - логируем
        logger.error(f"Unhandled exception: {error_message}", exc_info=True)
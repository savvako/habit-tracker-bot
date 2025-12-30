#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import sqlite3
import logging
from datetime import datetime, timedelta
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

logger = logging.getLogger(__name__)
scheduler = AsyncIOScheduler()

# Глобальная переменная для бота
bot_instance = None

def set_bot(bot: Bot):
    """Устанавливает экземпляр бота для отправки уведомлений."""
    global bot_instance
    bot_instance = bot


def get_days_text(days_list):
    """Преобразует список дней в читаемый текст."""
    days_map = {
        '1': 'Пн', '2': 'Вт', '3': 'Ср',
        '4': 'Чт', '5': 'Пт', '6': 'Сб', '7': 'Вс'
    }
    return ', '.join(days_map.get(day, day) for day in days_list)


async def send_reminder(user_id: int, habit: str):
    """Отправляет напоминание пользователю."""
    if not bot_instance:
        logger.error("Bot instance not set for reminders!")
        return

    try:
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Выполнено", callback_data=f"reminder_done_{habit}")],
            [InlineKeyboardButton(text="⏰ Отложить на 30 мин", callback_data=f"reminder_snooze_{habit}")]
        ])

        await bot_instance.send_message(
            user_id,
            f"<b>Напоминание!</b>\n\n"
            f"Пора выполнить привычку: <b>{habit}</b>\n"
            f"Не забудь отметить выполнение командой /track",
            reply_markup=keyboard,
            parse_mode='HTML'
        )
        logger.info(f"Reminder sent for user {user_id}, habit: {habit}")

    except Exception as e:
        logger.error(f"Failed to send reminder to {user_id}: {e}")

def add_reminder_to_scheduler(user_id: int, habit: str, time_str: str, days_list):
    """Добавляет напоминание в планировщик."""
    try:
        hour, minute = map(int, time_str.split(':'))

        for day in days_list:
            # Преобразуем день недели (1-Пн, 7-Вс) в формат cron
            # В cron: 0-Пн, 6-Вс, поэтому вычитаем 1
            cron_day = int(day) - 1

            job_id = f"reminder_{user_id}_{habit}_{day}"
            scheduler.add_job(
                send_reminder,
                'cron',
                day_of_week=cron_day,
                hour=hour,
                minute=minute,
                id=job_id,
                args=[user_id, habit],
                replace_existing=True
            )
            logger.info(f"Added reminder job: {job_id}")

    except Exception as e:
        logger.error(f"Failed to add reminder to scheduler: {e}")


def load_all_reminders():
    """Загружает все напоминания из базы и добавляет в планировщик."""
    try:
        conn = sqlite3.connect('habits.db')
        cursor = conn.cursor()

        cursor.execute("SELECT user_id, habit, time, days FROM reminders WHERE enabled = 1")
        reminders = cursor.fetchall()

        for user_id, habit, time_str, days_str in reminders:
            days_list = days_str.split(',')
            add_reminder_to_scheduler(user_id, habit, time_str, days_list)

        conn.close()
        logger.info(f"Loaded {len(reminders)} reminders from database")

    except Exception as e:
        logger.error(f"Failed to load reminders: {e}")


def add_reminder_to_db(user_id: int, habit: str, time_str: str, days_list):
    """Добавляет напоминание в базу данных."""
    try:
        conn = sqlite3.connect('habits.db')
        cursor = conn.cursor()

        days_str = ','.join(days_list)

        cursor.execute("""
            INSERT INTO reminders (user_id, habit, time, days, created_at)
            VALUES (?, ?, ?, ?, ?)
        """, (user_id, habit, time_str, days_str, datetime.now().strftime('%Y-%m-%d %H:%M:%S')))

        conn.commit()
        reminder_id = cursor.lastrowid
        conn.close()

        # Добавляем в планировщик
        add_reminder_to_scheduler(user_id, habit, time_str, days_list)

        logger.info(f"Reminder added to DB for user {user_id}, habit: {habit}")
        return reminder_id

    except Exception as e:
        logger.error(f"Failed to add reminder to DB: {e}")
        return None

def get_user_reminders(user_id: int):
    """Получает все напоминания пользователя."""
    try:
        conn = sqlite3.connect('habits.db')
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id, habit, time, days, enabled 
            FROM reminders 
            WHERE user_id = ?
            ORDER BY time
        """, (user_id,))

        reminders = []
        for row in cursor.fetchall():
            rem_id, habit, time_str, days_str, enabled = row
            days_list = days_str.split(',')
            reminders.append({
                'id': rem_id,
                'habit': habit,
                'time': time_str,
                'days': get_days_text(days_list),
                'enabled': bool(enabled)
            })

        conn.close()
        return reminders

    except Exception as e:
        logger.error(f"Failed to get user reminders: {e}")
        return []


def update_reminder(reminder_id: int, new_time: str, new_days: list):
    """Обновляет напоминание в базе и планировщике."""
    try:
        conn = sqlite3.connect('habits.db')
        cursor = conn.cursor()

        # Получаем старые данные
        cursor.execute(
            "SELECT user_id, habit FROM reminders WHERE id = ?",
            (reminder_id,)
        )
        result = cursor.fetchone()

        if not result:
            conn.close()
            return False

        user_id, habit = result

        # Обновляем в базе
        days_str = ','.join(sorted(new_days))
        cursor.execute("""
            UPDATE reminders 
            SET time = ?, days = ?
            WHERE id = ?
        """, (new_time, days_str, reminder_id))

        conn.commit()
        conn.close()

        # Удаляем старые задачи из планировщика
        for job in scheduler.get_jobs():
            if job.id.startswith(f"reminder_{user_id}_{habit}"):
                job.remove()

        # Добавляем новые задачи
        add_reminder_to_scheduler(user_id, habit, new_time, new_days)

        logger.info(f"Reminder {reminder_id} updated: {new_time}, days: {days_str}")
        return True

    except Exception as e:
        logger.error(f"Failed to update reminder {reminder_id}: {e}")
        return False

def delete_reminder(reminder_id: int):
    """Удаляет напоминание."""
    try:
        # Удаляем из планировщика
        for job in scheduler.get_jobs():
            if job.id.startswith(f"reminder_{reminder_id}_"):
                job.remove()

        # Удаляем из базы
        conn = sqlite3.connect('habits.db')
        cursor = conn.cursor()
        cursor.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
        conn.commit()
        conn.close()

        logger.info(f"Reminder {reminder_id} deleted")
        return True

    except Exception as e:
        logger.error(f"Failed to delete reminder {reminder_id}: {e}")
        return False
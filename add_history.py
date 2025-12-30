#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import sqlite3
from datetime import datetime, timedelta
import random
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def add_historical_data():
    """Добавляет исторические данные для тестирования"""
    try:
        conn = sqlite3.connect('habits.db')
        cursor = conn.cursor()

        # Основной пользователь (ваш ID)
        user_id = 452206459

        # Список тестовых привычек
        test_habits = [
            "Пить воду",
            "Утренняя зарядка",
            "Чтение 30 минут",
            "Прогулка на свежем воздухе",
            "Ранний подъем",
            "Изучение английского",
        ]

        # Сначала добавляем привычки, если их нет
        for habit in test_habits:
            cursor.execute("""
                SELECT 1 FROM habits 
                WHERE user_id = ? AND habit = ? 
                LIMIT 1
            """, (user_id, habit))

            if not cursor.fetchone():
                # Добавляем запись на сегодня (не выполнено)
                today = datetime.now().strftime('%Y-%m-%d')
                cursor.execute("""
                    INSERT INTO habits (user_id, habit, date, completed)
                    VALUES (?, ?, ?, ?)
                """, (user_id, habit, today, 0))
                print(f"Добавлена привычка: {habit}")

        conn.commit()

        # Добавляем исторические данные за последние 60 дней
        print(f"\nДобавляем историю за 60 дней...")

        total_added = 0
        today = datetime.now()

        for days_ago in range(1, 61):  # 60 дней
            date = (today - timedelta(days=days_ago)).strftime('%Y-%m-%d')

            for habit in test_habits:
                # Разная вероятность выполнения для разных привычек
                if "пить воду" in habit.lower():
                    probability = 0.90  # Очень высокая
                elif "зарядка" in habit.lower() or "подъем" in habit.lower():
                    probability = 0.65  # Средняя
                elif "отказ" in habit.lower():
                    probability = 0.40  # Низкая
                else:
                    probability = 0.75  # Высокая

                # Случайное выполнение
                if random.random() < probability:
                    completed = 1
                else:
                    completed = 0

                # Проверяем, нет ли уже записи на эту дату
                cursor.execute("""
                    SELECT 1 FROM habits 
                    WHERE user_id = ? AND habit = ? AND date = ?
                """, (user_id, habit, date))

                if not cursor.fetchone():
                    cursor.execute("""
                        INSERT INTO habits (user_id, habit, date, completed)
                        VALUES (?, ?, ?, ?)
                    """, (user_id, habit, date, completed))
                    total_added += 1

        conn.commit()
        conn.close()

        print(f"\nГотово! Добавлено:")
        print(f"   - Привычек: {len(test_habits)}")
        print(f"   - Исторических записей: {total_added}")
        print(f"   - Период: последние 60 дней")

        # Показываем статистику
        show_statistics(user_id)

    except Exception as e:
        logger.error(f"Ошибка: {e}")


def show_statistics(user_id):
    """Показывает статистику после добавления"""
    try:
        conn = sqlite3.connect('habits.db')
        cursor = conn.cursor()

        print(f"\n Статистика для пользователя {user_id}:")

        # Общее количество записей
        cursor.execute("SELECT COUNT(*) FROM habits WHERE user_id = ?", (user_id,))
        total = cursor.fetchone()[0]
        print(f"Всего записей: {total}")

        # Количество уникальных привычек
        cursor.execute("SELECT COUNT(DISTINCT habit) FROM habits WHERE user_id = ?", (user_id,))
        habits_count = cursor.fetchone()[0]
        print(f"Уникальных привычек: {habits_count}")

        # Статистика по привычкам
        print(f"\nПрогресс по привычкам (за все время):")
        cursor.execute("""
            SELECT 
                habit,
                COUNT(*) as total_days,
                SUM(completed) as completed_days,
                ROUND(SUM(completed) * 100.0 / COUNT(*), 1) as percentage
            FROM habits 
            WHERE user_id = ?
            GROUP BY habit
            ORDER BY percentage DESC
        """, (user_id,))

        for habit, total_days, completed, percentage in cursor.fetchall():
            progress_bar = "█" * int(percentage / 5) + "░" * (20 - int(percentage / 5))
            print(f"{habit:<25} {progress_bar} {completed:3}/{total_days:3} ({percentage:.1f}%)")

        # Статистика за последние 7 дней
        week_ago = (datetime.now() - timedelta(days=7)).strftime('%Y-%m-%d')
        print(f"\nЗа последние 7 дней (с {week_ago}):")
        cursor.execute("""
            SELECT 
                habit,
                SUM(completed) as completed,
                COUNT(*) as total,
                ROUND(SUM(completed) * 100.0 / COUNT(*), 1) as percentage
            FROM habits 
            WHERE user_id = ? AND date >= ?
            GROUP BY habit
            ORDER BY completed DESC
        """, (user_id, week_ago))

        for habit, completed, total, percentage in cursor.fetchall():
            if total > 0:
                print(f"  {habit:<25}: {completed}/{total} дней ({percentage:.0f}%)")

        conn.close()

    except Exception as e:
        logger.error(f"Ошибка при показе статистики: {e}")


if __name__ == "__main__":
    add_historical_data()
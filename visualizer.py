#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import matplotlib.pyplot as plt
import os
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


def generate_stats_plot(data, user_id, days=7):
    """Генерация графика статистики привычек."""
    try:
        if not data:
            logger.error(f"No data provided for user {user_id}")
            return None

        # Группируем данные по привычкам
        habits = {}
        for habit, completed in data:
            if habit not in habits:
                habits[habit] = {'completed': 0, 'total': 0}
            habits[habit]['total'] += 1
            habits[habit]['completed'] += completed

        if not habits:
            logger.error(f"No valid habits data for user {user_id}")
            return None

        # Создание графика
        plt.figure(figsize=(10, 6))

        # Сортируем по проценту выполнения
        sorted_habits = sorted(habits.items(),
                               key=lambda x: x[1]['completed'] / x[1]['total'] if x[1]['total'] > 0 else 0,
                               reverse=True)

        habit_names = [h[0] for h in sorted_habits]
        progress = [h[1]['completed'] / h[1]['total'] * 100 if h[1]['total'] > 0 else 0
                    for h in sorted_habits]

        # Цвета в зависимости от прогресса
        colors = ['#4CAF50' if p >= 80 else
                  '#FFC107' if p >= 50 else
                  '#F44336' for p in progress]

        bars = plt.bar(habit_names, progress, color=colors)

        # Добавляем значения на столбцы
        for bar, value in zip(bars, progress):
            plt.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1,
                     f'{value:.1f}%', ha='center', va='bottom', fontsize=9)

        plt.xlabel('Привычки')
        plt.ylabel('Процент выполнения (%)')
        plt.title(f'Прогресс привычек за {days} дней')
        plt.xticks(rotation=45, ha='right')
        plt.ylim(0, 105)
        plt.grid(axis='y', alpha=0.3)
        plt.tight_layout()

        # Создаем папку для графиков, если её нет
        os.makedirs('plots', exist_ok=True)
        plot_file = f'plots/stats_{user_id}_{datetime.now().strftime("%Y%m%d_%H%M%S")}.png'

        plt.savefig(plot_file, dpi=150)
        plt.close()

        logger.info(f"Generated stats plot for user {user_id}: {plot_file}")
        return plot_file

    except Exception as e:
        logger.error(f"Failed to generate stats plot for user {user_id}: {e}")
        return None
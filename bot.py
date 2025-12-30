import asyncio
import logging
from aiogram import Bot, Dispatcher, types
from handlers import setup_handlers
from database import init_db

# Конфигурация
API_TOKEN = '8504364499:AAEFEw0hzGiaCVYard-JU-uWt7G0bZG1xCc'
LOG_LEVEL = logging.INFO

# Настройка логирования
logging.basicConfig(
    level=LOG_LEVEL,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


async def main():
    """Инициализация и запуск бота."""
    logger.info("Starting bot...")

    # Инициализация базы данных
    init_db()

    # Инициализация бота
    bot = Bot(token=API_TOKEN)
    dp = Dispatcher()

    from reminders import set_bot
    set_bot(bot)

    # Настройка меню команд
    commands = [
        types.BotCommand(command="start", description="Запустить бота"),
        types.BotCommand(command="add", description="Добавить привычку"),
        types.BotCommand(command="track", description="Отметить выполнение сегодня"),
        types.BotCommand(command="progress", description="Прогресс по привычке"),
        types.BotCommand(command="stats", description="Статистика с графиком"),
        types.BotCommand(command="calendar", description="Календарь выполнения"),
        types.BotCommand(command="reminders", description="Напоминания"),
        types.BotCommand(command="delete", description="Удалить привычку"),
        types.BotCommand(command="help", description="Помощь по командам"),
    ]

    try:
        await bot.set_my_commands(commands)
        logger.info("Меню команд установлено успешно.")
    except Exception as e:
        logger.warning(f"Не удалось установить меню команд: {e}")
        logger.info("Бот запускается без меню команд.")

    from reminders import scheduler, load_all_reminders

    try:
        load_all_reminders()
        scheduler.start()
        logger.info("Планировщик напоминаний запущен.")
    except Exception as e:
        logger.error(f"Ошибка при запуске планировщика: {e}")
        logger.info("Напоминания будут недоступны.")

    # Настройка обработчиков
    setup_handlers(dp)

    # Запуск бота
    try:
        await dp.start_polling(bot)
    except Exception as e:
        logger.error(f"Bot crashed: {e}")
    finally:
        try:
            scheduler.shutdown()
        except:
            pass
        await bot.session.close()

if __name__ == '__main__':
    asyncio.run(main())
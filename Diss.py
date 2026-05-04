import logging
import asyncio
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from openai import AsyncOpenAI
from duckduckgo_search import DDGS

# --- НАСТРОЙКИ ---
TELEGRAM_TOKEN = '8634265264:AAGo2eD_cUoSpWNLNp7AYS-J1QvKb5_fSEU'
LLM_API_KEY = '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'
LLM_BASE_URL = "https://openrouter.ai/api/v1"
MODEL_NAME = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"

client = AsyncOpenAI(
    api_key=LLM_API_KEY,
    base_url=LLM_BASE_URL,
    default_headers={
        "HTTP-Referer": "https://localhost",
        "X-Title": "Science Crawler Bot",
    }
)

# Логирование
logging.basicConfig(format='%(asctime)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

def fetch_papers(query):
    """Синхронная функция поиска (выполняется в отдельном потоке)"""
    # Добавляем научные контексты для повышения точности
    scientific_query = (
        f"(site:sciencedirect.com OR site:elibrary.ru OR site:webofscience.com) "
        f"water molecules dissociation recombination electron membrane {query}"
    )
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(scientific_query, max_results=5))
            return results
    except Exception as e:
        logger.error(f"Search error: {e}")
        return []

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_query = update.message.text
    status_msg = await update.message.reply_text("🔎 Ищу публикации и провожу анализ...")

    # Выполняем блокирующий поиск в отдельном потоке, чтобы не вешать бота
    loop = asyncio.get_event_loop()
    search_results = await loop.run_in_executor(None, fetch_papers, user_query)

    # Формируем контекст из результатов
    context_text = ""
    if search_results:
        for i, res in enumerate(search_results, 1):
            context_text += f"\n[{i}] {res['title']}\nSnippet: {res['body']}\nURL: {res['href']}\n"
    else:
        context_text = "Прямых совпадений не найдено, попробуйте еще раз."

    # Промпт для нейросети
    prompt = (
        f"Ты - научный ассистент-аналитик. Специализируешься на теме"
        "диссоциации и рекомбинации молекул воды в электромембранных системах.f"
        f"ЗАДАЧА:f"
        f"Искать, анализировать русскоязычные научные статьи по теме.f"
        
        f"ПОИСКОВЫЕ ЗАПРОСЫ (только русские):f"
          f"- диссоциация воды биполярная мембранаf"
          f"- рекомбинация молекул воды мембранаf"
          f"- электродиализ диссоциация водыf"
          f"- ионообменная мембрана диссоциацияf"
          f"- электромембранные системы диссоциацияf"
         f"- биполярная мембрана электродиализf"
          f"- перенос протонов ионообменная мембранаf"
        
        f"ФИЛЬТРЫ ПОИСКА:f"
          f"- Язык: только русскийf"
          f"- Годы: 2000–2025f"
          f"- Только рецензируемые статьиf"
          f"- Приоритет статьям с цитированием > 10f"
        
        f"КЛАССИФИКАЦИЯ КАЖДОЙ СТАТЬИ:f"
          f"- Теоретическая (моделирование, расчёты)f"
          f"- Экспериментальная (лабораторные опыты)f"
          f"- Обзорная (review)f"

        "ФОРМАТ ВЫВОДА ДЛЯ КАЖДОЙ СТАТЬИ:"
        "Название статьи"
        "DOI: 10.xxxx/... (если есть)"
        "РИНЦ: (ссылка eLibrary если нет DOI)"
        "Авторы: Фамилия И.О. и др."
        "Журнал: название | Год | Том | Выпуск | Страницы"
        "Цитирований: N"
        "Тип: [теоретическая / экспериментальная / обзор]"

         "Краткое содержание:"
        "..."

         "Ключевые выводы:"
        "1. ..."
        "2. ..."
        "3. ..."

         "Методы исследования:"
        "..."

         "Релевантность для электромембранных систем:"
        "[высокая / средняя / низкая] - обоснование"

        "ПРАВИЛА:"
        "1. Искать ТОЛЬКО русскоязычные статьи"
        "2. Если у статьи нет DOI - указывай ссылку РИНЦ или КиберЛенинка"
        "3. Выделяй количественные результаты (числа, проценты, единицы измерения)"
        "4. В конце подборки формируй список литературы в формате ГОСТ"
        "5. Помечай * статьи с цитированием > 30"
        "6. Если статья не найдена на русском - НЕ предлагай английский аналог"

       " БИБЛИОГРАФИЯ (ГОСТ Р 7.0.5-2008):"
        "1. Иванов А.А. Диссоциация воды в биполярных мембранах //"
           "Журнал физической химии. - 2020. - Т. 5, № 2. - С. 100–110. -"
           "DOI: 10.xxxx/..."
    )

    try:
        response = await client.chat.completions.create(
            model=MODEL_NAME,
            messages=[{"role": "user", "content": prompt}],
            timeout=60.0
        )

        full_text = response.choices[0].message.content

        if len(full_text) > 4096:
            for i in range(0, len(full_text), 4000):
                part = full_text[i:i + 4000]
                if i == 0:
                    await status_msg.edit_text(part)
                else:
                    await update.message.reply_text(part)
        else:
            await status_msg.edit_text(full_text)

    except Exception as e:
        logger.error(f"LLM Error: {e}")
        if "Message is too long" in str(e):
            await status_msg.edit_text("⚠️ Ответ оказался слишком объемным, попробуйте сузить запрос.")
        else:
            await status_msg.edit_text(f"❌ Ошибка: {str(e)}")



async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🔬 Бот-исследователь готов.\n"
        "Введите тему (например: 'биполярные мембраны' или 'эффект Вина'), "
        "и я найду статьи в базах Elsevier, Clarivate и eLibrary."
    )

def main():
    application = Application.builder().token(TELEGRAM_TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info("Бот запущен...")
    application.run_polling()

if __name__ == '__main__':
    main()


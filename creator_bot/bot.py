from __future__ import annotations

import asyncio
import logging
import re
import time
import warnings
from contextlib import suppress
from html import escape

from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, ReplyKeyboardRemove, Update
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from .config import BotConfig, load_config
from .form import ACCOUNT_PLATFORMS, FORM_FIELDS, SELF_ACCOUNT_FIELD_MAP, SELF_FORM_FIELDS
from .formatting import creator_card, form_summary
from .sheets import SheetsStore

COLLECT_FIELD, CONFIRM_ADD, SELF_COLLECT_FIELD, SELF_CONFIRM_ADD = range(4)

logger = logging.getLogger(__name__)

ACCESS_CACHE_TTL_SECONDS = 600
ACCESS_DENIED_CACHE_TTL_SECONDS = 30
DASHBOARD_CACHE_TTL_SECONDS = 120

BTN_ADD = "➕ Добавить блогера"
BTN_QUICK_ADD = "⚡ Быстрая анкета"
BTN_FIND = "🔎 Найти блогера"
BTN_CREATORS = "👥 Список блогеров"
BTN_EDIT = "✏️ Изменить блогера"
BTN_DELETE = "🗑 Удалить блогера"
BTN_RESTORE = "♻️ Восстановить"
BTN_REPORT = "📊 Отчет"
BTN_ISSUES = "⚠️ Ошибки"
BTN_SYNC = "🔄 Обновить стату"
BTN_LINK_POSTS = "🔗 Привязать посты"
BTN_TOP = "📈 Топ блогеров"
BTN_INACTIVE = "🕒 Не выкладывали"
BTN_BACKUP = "💾 Бэкап"
BTN_REQUESTS = "⏳ Заявки"
BTN_MY_ID = "🪪 Мой ID"
BTN_HELP = "❓ Помощь"

MENU_BUTTONS = {
    BTN_ADD,
    BTN_QUICK_ADD,
    BTN_FIND,
    BTN_CREATORS,
    BTN_EDIT,
    BTN_DELETE,
    BTN_RESTORE,
    BTN_REPORT,
    BTN_ISSUES,
    BTN_SYNC,
    BTN_LINK_POSTS,
    BTN_TOP,
    BTN_INACTIVE,
    BTN_BACKUP,
    BTN_REQUESTS,
    BTN_MY_ID,
    BTN_HELP,
}


def main() -> None:
    warnings.filterwarnings("ignore", message="If 'per_message=False'.*")
    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        level=logging.INFO,
    )
    for logger_name in ("httpx", "httpcore", "telegram.request"):
        logging.getLogger(logger_name).setLevel(logging.WARNING)

    config = load_config()
    store = SheetsStore(config)

    application = (
        Application.builder()
        .token(config.telegram_bot_token)
        .post_init(on_startup)
        .post_shutdown(on_shutdown)
        .build()
    )
    application.bot_data["config"] = config
    application.bot_data["store"] = store
    application.bot_data["access_cache"] = {}

    add_conversation = ConversationHandler(
        entry_points=[
            CommandHandler("add_creator", add_creator),
            MessageHandler(filters.Regex(f"^{BTN_ADD}$"), add_creator),
            CallbackQueryHandler(add_creator_from_menu, pattern="^menu:add$"),
        ],
        states={
            COLLECT_FIELD: [MessageHandler(filters.TEXT & ~filters.COMMAND, collect_field)],
            CONFIRM_ADD: [CallbackQueryHandler(confirm_add, pattern="^(confirm_add|cancel_add)$")],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        per_chat=True,
        per_user=True,
    )

    creator_intake_conversation = ConversationHandler(
        entry_points=[
            CommandHandler("start", start_or_creator_intake),
            CommandHandler("anketa", creator_intake),
            CommandHandler("creator_form", creator_intake),
            CommandHandler("mydata", my_creator_data),
            CommandHandler("edit_mydata", edit_my_creator_data),
            CallbackQueryHandler(creator_intake_from_button, pattern="^creator_intake:start$"),
            CallbackQueryHandler(edit_my_creator_data_from_button, pattern="^self_creator:edit$"),
            CallbackQueryHandler(my_creator_data_from_button, pattern="^self_creator:view$"),
        ],
        states={
            SELF_COLLECT_FIELD: [MessageHandler(filters.TEXT & ~filters.COMMAND, collect_self_creator_field)],
            SELF_CONFIRM_ADD: [CallbackQueryHandler(confirm_self_creator, pattern="^(creator_confirm_add|creator_cancel_add)$")],
        },
        fallbacks=[CommandHandler("cancel", cancel_creator_intake)],
        per_chat=True,
        per_user=True,
    )

    application.add_handler(creator_intake_conversation)
    application.add_handler(CommandHandler("menu", menu_command))
    application.add_handler(CommandHandler("dashboard", menu_command))
    application.add_handler(CommandHandler("manager", request_manager_access))
    application.add_handler(
        MessageHandler(
            filters.Regex(re.compile(r"^/?менеджер(?:@\w+)?(?:\s|$)", re.IGNORECASE)),
            request_manager_access,
        )
    )
    application.add_handler(CommandHandler("blogger_help", blogger_help))
    application.add_handler(CommandHandler("quick_add", quick_add))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("my_id", my_id))
    application.add_handler(CommandHandler("report", report_link))
    application.add_handler(CommandHandler("issues", issues))
    application.add_handler(CommandHandler("sync_posts", sync_posts))
    application.add_handler(CommandHandler("creators", creators_list))
    application.add_handler(CommandHandler("new_links", new_links_for_external_bot))
    application.add_handler(CommandHandler("link_posts", link_posts))
    application.add_handler(CommandHandler("top", top_creators))
    application.add_handler(CommandHandler("inactive", inactive_creators))
    application.add_handler(CommandHandler("backup", backup_data))
    application.add_handler(CommandHandler("audit", audit_log))
    application.add_handler(CommandHandler("access_requests", access_requests))
    application.add_handler(add_conversation)
    application.add_handler(CommandHandler("cancel", cancel))
    application.add_handler(CommandHandler("find_creator", find_creator))
    application.add_handler(CommandHandler("edit_creator", edit_creator))
    application.add_handler(CommandHandler("set_account", set_account))
    application.add_handler(CommandHandler("restore_creator", restore_creator))
    application.add_handler(CommandHandler("delete_creator", delete_creator))
    application.add_handler(CallbackQueryHandler(access_callback, pattern="^access_(approve|deny):"))
    application.add_handler(CallbackQueryHandler(access_request_callback, pattern="^access_request:create$"))
    application.add_handler(CallbackQueryHandler(menu_callback, pattern="^menu:"))
    application.add_handler(CallbackQueryHandler(creator_type_callback, pattern="^creator_type:"))
    application.add_handler(CallbackQueryHandler(link_post_callback, pattern="^link_(pick|create|refresh):"))
    application.add_handler(CallbackQueryHandler(restore_callback, pattern="^(restore|restore_cancel):"))
    application.add_handler(CallbackQueryHandler(archive_callback, pattern="^(archive|archive_cancel):"))
    application.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, group_new_members))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, menu_router))

    application.add_error_handler(on_error)

    logger.info("Creator bot started")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Unhandled error while processing update", exc_info=context.error)

    chat_id = None
    if isinstance(update, Update) and update.effective_chat is not None:
        chat_id = update.effective_chat.id
    if chat_id is None:
        return

    with suppress(TelegramError):
        await context.bot.send_message(
            chat_id=chat_id,
            text="⚠️ Что-то пошло не так. Попробуйте ещё раз чуть позже.",
        )


async def on_startup(application: Application) -> None:
    application.bot_data["sync_lock"] = asyncio.Lock()
    await application.bot.set_my_commands(
        [
            BotCommand("anketa", "Заполнить анкету блогера"),
            BotCommand("mydata", "Посмотреть свои данные"),
            BotCommand("edit_mydata", "Изменить свои данные"),
            BotCommand("cancel", "Отменить заполнение"),
            BotCommand("blogger_help", "Инструкция для блогеров в группе"),
            BotCommand("manager", "Получить роль менеджера"),
        ]
    )
    config: BotConfig = application.bot_data["config"]
    if config.auto_sync_interval_minutes <= 0:
        return
    application.bot_data["auto_sync_task"] = asyncio.create_task(auto_sync_loop(application))


async def _ensure_schema_background(application: Application) -> None:
    store: SheetsStore = application.bot_data["store"]
    try:
        await asyncio.to_thread(store.ensure_schema)
        logger.info("Schema check complete")
    except Exception:
        logger.exception("Schema check failed")


async def on_shutdown(application: Application) -> None:
    for task_key in ("auto_sync_task",):
        task = application.bot_data.get(task_key)
        if not task:
            continue
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


async def auto_sync_loop(application: Application) -> None:
    config: BotConfig = application.bot_data["config"]
    interval_seconds = max(config.auto_sync_interval_minutes, 5) * 60

    while True:
        await asyncio.sleep(interval_seconds)
        try:
            result = await _rebuild_posts(application)
            logger.info("Auto sync complete: %s", result)
        except Exception:
            logger.exception("Auto sync failed")


async def start_or_creator_intake(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    args = [arg.strip().lower() for arg in context.args]
    if args and args[0] in {"mydata", "my_data"}:
        return await my_creator_data(update, context)
    if args and args[0] in {"edit_mydata", "edit_my_data"}:
        return await edit_my_creator_data(update, context)
    if args and args[0] in {"creator", "anketa", "blogger", "bloger"}:
        return await creator_intake(update, context)
    if args and args[0] in {"manager", "менеджер"}:
        await request_manager_access(update, context)
        return ConversationHandler.END
    await start_command(update, context)
    return ConversationHandler.END


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    message = update.effective_message
    if not user or not message:
        return

    store: SheetsStore = context.application.bot_data["store"]
    context.application.create_task(asyncio.to_thread(store.remember_owner, user.id, user.username, user.full_name))

    if await _has_access(update, context):
        await _send_dashboard(update, context)
        return

    if not _is_private_chat(update):
        await _send_creator_private_link(update, context)
        return

    await _send_public_start_options(update, context)


async def menu_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_access(update, context):
        return
    await _send_dashboard(update, context)


async def quick_add(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_access(update, context):
        return

    text = " ".join(context.args).strip()
    if not text:
        context.user_data["pending_menu_action"] = "quick_add"
        await update.effective_message.reply_text(
            _quick_add_prompt(),
            parse_mode=ParseMode.HTML,
            reply_markup=ReplyKeyboardRemove(),
            disable_web_page_preview=True,
        )
        return

    await _apply_quick_add_text(update, context, text)


async def request_manager_access(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    message = update.effective_message
    if not user or not message:
        return
    if await _has_access(update, context):
        await message.reply_text("Роль уже активна. Открываю рабочее меню менеджера.")
        await _send_dashboard(update, context)
        return

    store: SheetsStore = context.application.bot_data["store"]
    request = await asyncio.to_thread(
        store.create_access_request,
        user.id,
        user.username,
        user.full_name,
        message.chat_id,
    )
    sent = await _notify_access_request(context, request)
    note = "Заявка на роль менеджера отправлена главному админу." if sent else "Заявка на роль менеджера создана, но админ-чат пока не подключен."
    await message.reply_text(
        f"{note} Дождитесь подтверждения.\n\n"
        "После одобрения вы сможете добавлять, удалять и редактировать блогеров, смотреть статистику и отчет. "
        "Заявки, аудит и бэкапы останутся только у главного админа.",
        reply_markup=ReplyKeyboardRemove(),
    )


async def blogger_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if _is_private_chat(update):
        await _send_public_start_options(update, context)
        return
    await _send_group_blogger_help(update, context)


async def group_new_members(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if not message or not message.new_chat_members:
        return

    me = await context.bot.get_me()
    if any(member.id == me.id for member in message.new_chat_members):
        await _send_group_blogger_help(update, context)


async def access_request_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await _answer_callback(query)
    await request_manager_access(update, context)


async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await _answer_callback(query)

    if not await _has_access(update, context):
        await query.message.reply_text(
            "Доступ закрыт. Нажмите /manager или /менеджер, чтобы отправить заявку на роль менеджера.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    action = query.data.split(":", 1)[1]
    if action == "home":
        await _send_dashboard(update, context, edit=True)
        return
    if action == "quick_add":
        context.user_data["pending_menu_action"] = "quick_add"
        await query.message.reply_text(
            _quick_add_prompt(),
            parse_mode=ParseMode.HTML,
            reply_markup=ReplyKeyboardRemove(),
            disable_web_page_preview=True,
        )
        return
    if action == "find":
        context.user_data["pending_menu_action"] = "find"
        await query.message.reply_text("Введите имя, телефон, username или ID блогера.", reply_markup=ReplyKeyboardRemove())
        return
    if action == "edit":
        context.user_data["pending_menu_action"] = "edit"
        await query.message.reply_text(
            "Введите изменение:\n"
            "<code>CR-000001 phone +79990000000</code>\n\n"
            "Или аккаунт:\n"
            "<code>CR-000001 | Instagram | 1 | https://instagram.com/name | login@email.com | password_ref</code>",
            parse_mode=ParseMode.HTML,
            reply_markup=ReplyKeyboardRemove(),
            disable_web_page_preview=True,
        )
        return
    if action == "sync":
        started = _schedule_background_sync(context, query.message.chat_id, "ручной запуск из меню")
        text = (
            "Запустил обновление отчета в фоне. Когда таблица досчитается, пришлю результат сюда."
            if started
            else "Обновление уже идет. Дождитесь сообщения с результатом."
        )
        await query.message.reply_text(
            reply_markup=await _main_menu(update, context),
            text=text,
        )
        return
    if action == "link_posts":
        await link_posts(update, context)
        return
    if action == "creators":
        await creators_list(update, context)
        return
    if action == "top":
        await top_creators(update, context)
        return
    if action == "inactive":
        await inactive_creators(update, context)
        return
    if action == "backup":
        await backup_data(update, context)
        return
    if action == "report":
        await report_link(update, context)
        return
    if action == "issues":
        await issues(update, context)
        return
    if action == "requests":
        await access_requests(update, context)
        return
    if action == "help":
        await help_command(update, context)
        return

    await query.message.reply_text("Не понял кнопку. Откройте /menu.")


async def _send_dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE, edit: bool = False) -> None:
    metrics = await _get_dashboard_metrics(context)
    is_owner = await _is_owner(update, context)
    text = _dashboard_text(metrics)
    keyboard = _dashboard_keyboard(is_owner)
    reply_markup = await _main_menu(update, context)

    query = update.callback_query
    if edit and query:
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=keyboard)
        return

    await update.effective_message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard,
    )
    await update.effective_message.reply_text("Нижнее меню тоже на месте.", reply_markup=reply_markup)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_access(update, context):
        return

    text = (
        "<b>Главный бот креаторов</b>\n\n"
        "/menu - красивое главное меню\n"
        "/quick_add - добавить блогера одной анкетой\n"
        "/add_creator - добавить блогера через форму\n"
        "/creators - список блогеров и переключатель ИИ/реальный\n"
        "/find_creator запрос - найти блогера\n"
        "/edit_creator CR-000001 поле значение - изменить карточку\n"
        "/set_account CR-000001 | TikTok | 1 | профиль | логин | password_ref - изменить соцсеть\n"
        "/delete_creator запрос - убрать блогера из активного отчета\n"
        "/restore_creator запрос - восстановить блогера из архива\n"
        "/issues - показать проблемы в базе\n"
        "/sync_posts - пересчитать связи постов и статистику 7/30 дней\n"
        "/link_posts - привязать аккаунты из листа Посты к блогерам\n"
        "/new_links - выдать новые ссылки аккаунтов одним сообщением для другого бота\n"
        "/top - топ блогеров за 7/30 дней\n"
        "/inactive - кто не выкладывал 3+ дня\n"
        "/backup - бэкап BOT-листов, только главный админ\n"
        "/audit - последние изменения, только главный админ\n"
        "/report - открыть отчет\n"
        "/access_requests - заявки на роль менеджера, только главный админ\n"
        "/manager или /менеджер - отправить заявку на роль менеджера\n"
        "/my_id - показать ваш Telegram ID\n"
        "/cancel - отменить форму\n\n"
        "Поля для редактирования: <code>last_name</code>, <code>first_name</code>, "
        "<code>middle_name</code>, <code>phone</code>, <code>telegram_username</code>, "
        "<code>telegram_id</code>, <code>creator_type</code>, <code>comment</code>.\n"
        "Пример: <code>/edit_creator CR-000001 phone +79990000000</code>\n"
        "Аккаунт: <code>/set_account CR-000001 | Instagram | 2 | https://instagram.com/name | login@email.com | pass_ref</code>\n"
        "Название аккаунта в постах бот попробует получить сам из соцсети/ссылки."
    )
    await update.effective_message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=await _main_menu(update, context),
    )


async def my_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return
    username = f"@{user.username}" if user.username else "-"
    await update.effective_message.reply_text(
        f"Ваш Telegram ID: <code>{user.id}</code>\nUsername: {escape(username)}",
        parse_mode=ParseMode.HTML,
        reply_markup=await _main_menu(update, context),
    )


async def report_link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_access(update, context):
        return

    config: BotConfig = context.application.bot_data["config"]
    url = f"https://docs.google.com/spreadsheets/d/{config.google_spreadsheet_id}/edit"
    await update.effective_message.reply_text(
        f"Рабочий отчет: {url}",
        disable_web_page_preview=True,
        reply_markup=await _main_menu(update, context),
    )


async def issues(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_access(update, context):
        return

    store: SheetsStore = context.application.bot_data["store"]
    issue_rows = await asyncio.to_thread(store.list_issues, 20)
    if not issue_rows:
        await update.effective_message.reply_text(
            "Проблем не нашел: телефоны, аккаунты и дубли выглядят нормально.",
            reply_markup=await _main_menu(update, context),
        )
        return

    text = "<b>Что стоит проверить:</b>\n" + "\n".join(f"• {escape(row)}" for row in issue_rows)
    await update.effective_message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=await _main_menu(update, context),
    )


async def sync_posts(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_access(update, context):
        return

    started = _schedule_background_sync(context, update.effective_message.chat_id, "ручной запуск")
    text = (
        "Запустил обновление отчета в фоне. Можно продолжать работать с ботом, результат пришлю отдельным сообщением."
        if started
        else "Обновление уже идет. Дождитесь сообщения с результатом."
    )
    await update.effective_message.reply_text(
        text,
        reply_markup=await _main_menu(update, context),
    )


async def new_links_for_external_bot(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_access(update, context):
        return

    store: SheetsStore = context.application.bot_data["store"]
    pending = await asyncio.to_thread(store.pending_account_links_for_export, 300)

    selected = []
    total_length = 0
    for item in pending:
        link = str(item.get("link", "")).strip()
        if not link:
            continue
        next_length = total_length + len(link) + (1 if selected else 0)
        if next_length > 3900:
            break
        selected.append(item)
        total_length = next_length

    if not selected:
        await update.effective_message.reply_text("Новых ссылок нет.", disable_web_page_preview=True)
        return

    text = "\n".join(str(item.get("link", "")).strip() for item in selected)
    await update.effective_message.reply_text(text, disable_web_page_preview=True)
    await asyncio.to_thread(store.mark_account_links_exported, selected, _actor(update))


async def my_creator_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not _is_private_chat(update):
        await _send_creator_private_link(
            update,
            context,
            payload="mydata",
            button_text="Открыть свои данные",
            intro="Свои данные можно смотреть только в личке с ботом.",
        )
        return ConversationHandler.END

    match = await _find_own_creator(update, context)
    if not match:
        keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("Заполнить анкету", callback_data="creator_intake:start")]])
        await update.effective_message.reply_text(
            "Я пока не нашел вашу анкету.\n\n"
            "Нажмите кнопку ниже или команду /anketa, чтобы заполнить данные.",
            reply_markup=keyboard,
        )
        return ConversationHandler.END

    await update.effective_message.reply_text(
        creator_card(match["creator"], match["accounts"]),
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
        reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton("Изменить мои данные", callback_data="self_creator:edit")]]
        ),
    )
    await update.effective_message.reply_text(
        "Подсказка: /edit_mydata - изменить, /cancel - отменить заполнение.",
        reply_markup=ReplyKeyboardRemove(),
    )
    return ConversationHandler.END


async def my_creator_data_from_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await _answer_callback(query)
    return await my_creator_data(update, context)


async def edit_my_creator_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not _is_private_chat(update):
        await _send_creator_private_link(
            update,
            context,
            payload="edit_mydata",
            button_text="Изменить данные в личке",
            intro="Менять свои данные можно только в личке с ботом.",
        )
        return ConversationHandler.END

    match = await _find_own_creator(update, context)
    if not match:
        keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("Заполнить анкету", callback_data="creator_intake:start")]])
        await update.effective_message.reply_text(
            "Я пока не нашел вашу анкету по Telegram.\n\n"
            "Сначала заполните ее через /anketa. Если анкета уже есть, напишите менеджеру, чтобы он привязал ваш Telegram.",
            reply_markup=keyboard,
        )
        return ConversationHandler.END

    creator_id = str(match["creator"].get("creator_id", "")).strip()
    context.user_data["self_creator_form"] = _self_creator_form_from_match(match)
    context.user_data["self_creator_step"] = 0
    context.user_data["self_creator_mode"] = "edit"
    context.user_data["self_creator_edit_id"] = creator_id
    await update.effective_message.reply_text(
        f"Нашел вашу анкету: <code>{escape(creator_id)}</code>.\n\n"
        "Сейчас пройдем поля по шагам. Напишите новое значение или нажмите «Пропустить», чтобы оставить как сейчас.",
        parse_mode=ParseMode.HTML,
        reply_markup=ReplyKeyboardRemove(),
    )
    await _ask_self_creator_field(update, context)
    return SELF_COLLECT_FIELD


async def edit_my_creator_data_from_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await _answer_callback(query)
    return await edit_my_creator_data(update, context)


async def creator_intake(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not _is_private_chat(update):
        await _send_creator_private_link(update, context)
        return ConversationHandler.END

    existing = await _find_own_creator(update, context)
    if existing:
        creator_id = str(existing["creator"].get("creator_id", "")).strip()
        keyboard = InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("Изменить мои данные", callback_data="self_creator:edit")],
                [InlineKeyboardButton("Посмотреть анкету", callback_data="self_creator:view")],
            ]
        )
        await update.effective_message.reply_text(
            f"Ваша анкета уже есть в базе: <code>{escape(creator_id)}</code>.\n\n"
            "Чтобы поменять данные, нажмите кнопку ниже или команду /edit_mydata.",
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
        )
        return ConversationHandler.END

    context.user_data["self_creator_form"] = {}
    context.user_data["self_creator_step"] = 0
    context.user_data["self_creator_mode"] = "create"
    context.user_data.pop("self_creator_edit_id", None)
    await update.effective_message.reply_text(
        "Начинаем короткую анкету блогера. Тут 9 шагов вместо длинной формы.\n\n"
        "Для аккаунтов отправляйте все одним сообщением: <code>ссылка | логин | пароль</code>.\n"
        "Если есть только ссылка, отправьте только ссылку. Ненужные поля можно пропускать кнопкой.\n\n"
        "Логины и пароли пишите только здесь, в личке с ботом, не в группе.\n\n"
        "Команды: /mydata - посмотреть свои данные, /edit_mydata - изменить, /cancel - отменить.",
        parse_mode=ParseMode.HTML,
        reply_markup=ReplyKeyboardRemove(),
    )
    await _ask_self_creator_field(update, context)
    return SELF_COLLECT_FIELD


async def creator_intake_from_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await _answer_callback(query)
    return await creator_intake(update, context)


async def collect_self_creator_field(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    fields = _self_creator_fields()
    form_data = context.user_data.setdefault("self_creator_form", {})
    step = int(context.user_data.get("self_creator_step", 0))
    field = fields[step]
    value = (update.effective_message.text or "").strip()
    edit_mode = context.user_data.get("self_creator_mode") == "edit"

    if field.key in SELF_ACCOUNT_FIELD_MAP:
        profile_key, login_key, password_key = SELF_ACCOUNT_FIELD_MAP[field.key]
        if _is_skip(value):
            if not edit_mode:
                form_data[profile_key] = ""
                form_data[login_key] = ""
                form_data[password_key] = ""
        else:
            profile, login, password_ref = _parse_account_bundle(value)
            form_data[profile_key] = profile
            form_data[login_key] = login
            form_data[password_key] = password_ref
    else:
        if _is_skip(value):
            value = str(form_data.get(field.key, "") if edit_mode else "")

        if field.required and not value:
            await update.effective_message.reply_text(
                f"Поле «{field.prompt}» обязательное. Введите значение.",
                reply_markup=_field_keyboard(field.required and not edit_mode),
            )
            return SELF_COLLECT_FIELD

        if field.key == "telegram_username":
            value = _normalize_telegram_username_input(value)
        form_data[field.key] = value

    context.user_data["self_creator_step"] = step + 1

    if context.user_data["self_creator_step"] >= len(fields):
        data = _self_creator_data_with_telegram(update, form_data)
        context.user_data["self_creator_form"] = data
        confirm_label = "✅ Согласен, сохранить" if edit_mode else "✅ Согласен, отправить"
        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(confirm_label, callback_data="creator_confirm_add"),
                    InlineKeyboardButton("❌ Не согласен", callback_data="creator_cancel_add"),
                ]
            ]
        )
        await update.effective_message.reply_text(
            form_summary(data) + "\n\n" + _creator_account_ownership_notice(),
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
        )
        return SELF_CONFIRM_ADD

    await _ask_self_creator_field(update, context)
    return SELF_COLLECT_FIELD


async def confirm_self_creator(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await _answer_callback(query)

    if query.data == "creator_cancel_add":
        context.user_data.pop("self_creator_form", None)
        context.user_data.pop("self_creator_step", None)
        context.user_data.pop("self_creator_mode", None)
        context.user_data.pop("self_creator_edit_id", None)
        await query.edit_message_text("Анкета отменена. Без согласия данные не сохраняются.")
        return ConversationHandler.END

    data = dict(context.user_data.get("self_creator_form", {}))
    edit_mode = context.user_data.get("self_creator_mode") == "edit"
    creator_id = str(context.user_data.get("self_creator_edit_id") or "").strip()
    actor = f"self-update: {_actor(update)}" if edit_mode else f"self-submission: {_actor(update)}"

    context.user_data.pop("self_creator_form", None)
    context.user_data.pop("self_creator_step", None)
    context.user_data.pop("self_creator_mode", None)
    context.user_data.pop("self_creator_edit_id", None)

    await query.edit_message_text(
        "Принял, сохраняю анкету в таблицу. Это может занять немного времени, я напишу сюда результат.",
    )
    context.application.create_task(
        _background_self_creator_save(
            context=context,
            chat_id=query.message.chat_id,
            data=data,
            actor=actor,
            user=update.effective_user,
            edit_mode=edit_mode,
            creator_id=creator_id,
        )
    )
    return ConversationHandler.END


async def _background_self_creator_save(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int | str,
    data: dict[str, str],
    actor: str,
    user,
    edit_mode: bool,
    creator_id: str,
) -> None:
    store: SheetsStore = context.application.bot_data["store"]
    try:
        if edit_mode and creator_id:
            updated = await asyncio.to_thread(store.update_creator_from_self, creator_id, data, actor, False)
            if not updated:
                await context.bot.send_message(chat_id=chat_id, text="Не получилось сохранить изменения. Напишите менеджеру.")
                return
            action_text = "изменения сохранил"
            notify = _notify_creator_update
        else:
            creator_id = await asyncio.to_thread(store.add_creator, data, actor, False)
            action_text = "анкету получил"
            notify = _notify_creator_submission

        _schedule_background_report(context, chat_id, "после самоанкеты блогера")
        await notify(context, creator_id, data, user)
    except Exception as exc:
        logger.exception("Self creator save failed")
        await context.bot.send_message(
            chat_id=chat_id,
            text=f"Не получилось сохранить анкету в таблицу. Попробуйте еще раз или напишите менеджеру.\nОшибка: {exc}",
        )
        return

    await context.bot.send_message(
        chat_id=chat_id,
        text=(
            f"Спасибо, {action_text}. Ваш ID в базе: <b>{creator_id}</b>\n\n"
            "Команды на всякий случай: /mydata - посмотреть, /edit_mydata - изменить."
        ),
        parse_mode=ParseMode.HTML,
    )


async def cancel_creator_intake(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.pop("self_creator_form", None)
    context.user_data.pop("self_creator_step", None)
    context.user_data.pop("self_creator_mode", None)
    context.user_data.pop("self_creator_edit_id", None)
    await update.effective_message.reply_text("Ок, анкету отменил.", reply_markup=ReplyKeyboardRemove())
    return ConversationHandler.END


async def creators_list(update: Update, context: ContextTypes.DEFAULT_TYPE, edit: bool = False) -> None:
    if not await _require_access(update, context):
        return

    store: SheetsStore = context.application.bot_data["store"]
    rows = await asyncio.to_thread(store.list_creators, False, 20)
    text = _creators_list_text(rows)
    keyboard = _creators_list_keyboard(rows)
    query = update.callback_query

    if edit and query:
        await query.edit_message_text(
            text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )
        return

    await update.effective_message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard,
        disable_web_page_preview=True,
    )


async def creator_type_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await _answer_callback(query)
    if not await _has_access(update, context):
        await query.message.reply_text("Доступ закрыт. Нажмите /manager или /менеджер.")
        return

    try:
        _, creator_id, creator_type = query.data.split(":", 2)
    except ValueError:
        await query.message.reply_text("Не понял кнопку типа блогера. Откройте список заново.")
        return

    store: SheetsStore = context.application.bot_data["store"]
    updated = await asyncio.to_thread(store.set_creator_type, creator_id, creator_type, _actor(update), False)
    if not updated:
        await query.message.reply_text("Не получилось сохранить тип. Проверьте, что блогер еще есть в базе.")
        return

    _schedule_background_report(context, query.message.chat_id, "после изменения типа блогера")
    with suppress(TelegramError):
        await creators_list(update, context, edit=True)
        return
    await query.message.reply_text(
        "Тип блогера сохранен.",
        reply_markup=await _main_menu(update, context),
    )


async def link_posts(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_access(update, context):
        return

    store: SheetsStore = context.application.bot_data["store"]
    items = await asyncio.to_thread(store.list_unmatched_post_accounts, 15)
    context.user_data["unmatched_post_accounts"] = items
    if not items:
        await update.effective_message.reply_text(
            "Непривязанных аккаунтов из листа «Посты» не нашел. Можно обновить отчет кнопкой «Обновить стату».",
            reply_markup=await _main_menu(update, context),
        )
        return

    rows = []
    lines = ["<b>Непривязанные аккаунты из «Посты»</b>\n"]
    for index, item in enumerate(items, start=1):
        service = str(item.get("service", ""))
        account = str(item.get("account", ""))
        count = item.get("count", 0)
        platform_label = _platform_label(service)
        lines.append(f"{index}. <b>{escape(account)}</b> - <b>{escape(platform_label)}</b> - постов: <b>{count}</b>")
        button_label = _compact_button_label(f"{index}. {account} - {platform_label}", 58)
        rows.append([InlineKeyboardButton(button_label, callback_data=f"link_pick:{index - 1}")])
    rows.append([InlineKeyboardButton("🔄 Обновить список", callback_data="link_refresh:0")])

    await update.effective_message.reply_text(
        "\n".join(lines),
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(rows),
        disable_web_page_preview=True,
    )


async def link_post_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await _answer_callback(query)
    if not await _has_access(update, context):
        await query.message.reply_text("Доступ закрыт. Нажмите /manager или /менеджер.")
        return

    action, index_text = query.data.split(":", 1)
    if action == "link_refresh":
        await link_posts(update, context)
        return

    items = context.user_data.get("unmatched_post_accounts") or []
    try:
        index = int(index_text)
        item = items[index]
    except (ValueError, IndexError):
        await query.message.reply_text("Список устарел. Нажмите «Привязать посты» еще раз.")
        return

    context.user_data["link_selected_post_account"] = item
    if action == "link_create":
        await _create_creator_for_selected_post_account(update, context, item)
        return

    account = str(item.get("account", ""))
    service = str(item.get("service", ""))
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton("Создать нового блогера", callback_data=f"link_create:{index}")]]
    )
    context.user_data["pending_menu_action"] = "bind_post_account"
    await query.message.reply_text(
        "<b>К кому привязать аккаунт?</b>\n\n"
        f"Аккаунт в постах: <b>{escape(account)}</b>\n"
        f"Платформа: <b>{escape(_platform_label(service))}</b>\n\n"
        "Напишите ID блогера, например <code>CR-000012</code>, или имя/телефон для поиска.",
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard,
    )


async def top_creators(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_access(update, context):
        return

    store: SheetsStore = context.application.bot_data["store"]
    top_7 = await asyncio.to_thread(store.top_creators, 7, "views", 10)
    top_30 = await asyncio.to_thread(store.top_creators, 30, "views", 10)
    await update.effective_message.reply_text(
        _top_text(top_7, top_30),
        parse_mode=ParseMode.HTML,
        reply_markup=await _main_menu(update, context),
    )


async def inactive_creators(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_access(update, context):
        return

    store: SheetsStore = context.application.bot_data["store"]
    rows = await asyncio.to_thread(store.inactive_creators, 3, 20)
    if not rows:
        text = "Все активные блогеры выкладывали посты за последние 3 дня."
    else:
        lines = ["<b>Не выкладывали 3+ дня</b>"]
        for row in rows:
            lines.append(
                f"• <code>{escape(str(row.get('creator_id', '')))}</code> "
                f"{escape(str(row.get('full_name') or 'без имени'))} · последний пост: "
                f"<b>{escape(str(row.get('last_post_at') or 'нет'))}</b>"
            )
        text = "\n".join(lines)
    await update.effective_message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=await _main_menu(update, context),
    )


async def backup_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_owner(update, context):
        return

    store: SheetsStore = context.application.bot_data["store"]
    path = await asyncio.to_thread(store.create_backup, _actor(update))
    await update.effective_message.reply_text(
        f"Бэкап BOT-листов готов:\n<code>{escape(path)}</code>",
        parse_mode=ParseMode.HTML,
        reply_markup=await _main_menu(update, context),
    )


async def audit_log(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_owner(update, context):
        return

    store: SheetsStore = context.application.bot_data["store"]
    rows = await asyncio.to_thread(store.latest_audit, 10)
    if not rows:
        text = "История изменений пока пустая."
    else:
        lines = ["<b>Последние изменения</b>"]
        for row in rows:
            lines.append(
                f"• <code>{escape(str(row.get('timestamp', '')))}</code> "
                f"{escape(str(row.get('action', '')))} "
                f"<code>{escape(str(row.get('creator_id', '')))}</code> · "
                f"{escape(str(row.get('details', '')))}"
            )
        text = "\n".join(lines)
    await update.effective_message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=await _main_menu(update, context),
    )


async def access_requests(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_owner(update, context):
        return

    store: SheetsStore = context.application.bot_data["store"]
    requests = await asyncio.to_thread(store.pending_access_requests, 10)
    if not requests:
        await update.effective_message.reply_text(
            "Активных заявок нет.",
            reply_markup=await _main_menu(update, context),
        )
        return

    for request in requests:
        await update.effective_message.reply_text(
            _access_request_text(request),
            parse_mode=ParseMode.HTML,
            reply_markup=_access_keyboard(request),
        )


async def add_creator(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _require_access(update, context):
        return ConversationHandler.END

    context.user_data["creator_form"] = {}
    context.user_data["creator_step"] = 0
    await _ask_current_field(update, context)
    return COLLECT_FIELD


async def add_creator_from_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if query:
        await _answer_callback(query)
    return await add_creator(update, context)


async def menu_router(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_access(update, context):
        return

    text = (update.effective_message.text or "").strip()
    pending_action = context.user_data.get("pending_menu_action")

    if text in MENU_BUTTONS:
        context.user_data.pop("pending_menu_action", None)

    if text == BTN_ADD:
        return
    if text == BTN_QUICK_ADD:
        context.user_data["pending_menu_action"] = "quick_add"
        await update.effective_message.reply_text(
            _quick_add_prompt(),
            parse_mode=ParseMode.HTML,
            reply_markup=ReplyKeyboardRemove(),
            disable_web_page_preview=True,
        )
        return
    if text == BTN_FIND:
        context.user_data["pending_menu_action"] = "find"
        await update.effective_message.reply_text(
            "Введите имя, телефон, username или ID блогера.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return
    if text == BTN_EDIT:
        context.user_data["pending_menu_action"] = "edit"
        await update.effective_message.reply_text(
            "Введите изменение в формате:\n"
            "CR-000001 phone +79990000000\n\n"
            "Или соцсеть:\n"
            "CR-000001 | Instagram | 1 | ссылка/username | login@email.com | password_ref",
            reply_markup=ReplyKeyboardRemove(),
        )
        return
    if text == BTN_DELETE:
        context.user_data["pending_menu_action"] = "delete"
        await update.effective_message.reply_text(
            "Кого убрать из активного отчета? Введите имя, телефон, username или ID.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return
    if text == BTN_RESTORE:
        context.user_data["pending_menu_action"] = "restore"
        await update.effective_message.reply_text(
            "Кого восстановить из архива? Введите имя, телефон, username или ID.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return
    if text == BTN_REPORT:
        await report_link(update, context)
        return
    if text == BTN_ISSUES:
        await issues(update, context)
        return
    if text == BTN_SYNC:
        await sync_posts(update, context)
        return
    if text == BTN_LINK_POSTS:
        await link_posts(update, context)
        return
    if text == BTN_CREATORS:
        await creators_list(update, context)
        return
    if text == BTN_TOP:
        await top_creators(update, context)
        return
    if text == BTN_INACTIVE:
        await inactive_creators(update, context)
        return
    if text == BTN_BACKUP:
        await backup_data(update, context)
        return
    if text == BTN_REQUESTS:
        await access_requests(update, context)
        return
    if text == BTN_MY_ID:
        await my_id(update, context)
        return
    if text == BTN_HELP:
        await help_command(update, context)
        return

    if pending_action == "find":
        context.user_data.pop("pending_menu_action", None)
        await _send_find_results(update, context, text)
        return
    if pending_action == "quick_add":
        context.user_data.pop("pending_menu_action", None)
        await _apply_quick_add_text(update, context, text)
        return
    if pending_action == "edit":
        context.user_data.pop("pending_menu_action", None)
        await _apply_edit_text(update, context, text)
        return
    if pending_action == "delete":
        context.user_data.pop("pending_menu_action", None)
        await _send_delete_results(update, context, text)
        return
    if pending_action == "restore":
        context.user_data.pop("pending_menu_action", None)
        await _send_restore_results(update, context, text)
        return
    if pending_action == "bind_post_account":
        context.user_data.pop("pending_menu_action", None)
        await _bind_selected_post_account(update, context, text)
        return

    await update.effective_message.reply_text(
        "Выберите действие в меню.",
        reply_markup=await _main_menu(update, context),
    )


async def collect_field(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    form_data = context.user_data.setdefault("creator_form", {})
    step = int(context.user_data.get("creator_step", 0))
    field = FORM_FIELDS[step]
    value = (update.effective_message.text or "").strip()

    if _is_skip(value):
        value = ""

    if field.required and not value:
        await update.effective_message.reply_text(
            f"Поле «{field.prompt}» обязательное. Введите значение.",
            reply_markup=_field_keyboard(field.required),
        )
        return COLLECT_FIELD

    form_data[field.key] = value
    context.user_data["creator_step"] = step + 1

    if context.user_data["creator_step"] >= len(FORM_FIELDS):
        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("Сохранить", callback_data="confirm_add"),
                    InlineKeyboardButton("Отменить", callback_data="cancel_add"),
                ]
            ]
        )
        await update.effective_message.reply_text(
            form_summary(form_data),
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
        )
        return CONFIRM_ADD

    await _ask_current_field(update, context)
    return COLLECT_FIELD


async def confirm_add(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await _answer_callback(query)

    if query.data == "cancel_add":
        context.user_data.pop("creator_form", None)
        context.user_data.pop("creator_step", None)
        await query.edit_message_text("Добавление отменено.")
        await query.message.reply_text(
            "Меню снова на месте.",
            reply_markup=await _main_menu(update, context),
        )
        return ConversationHandler.END

    if not await _require_access(update, context):
        await query.edit_message_text("Нет доступа к сохранению.")
        return ConversationHandler.END

    store: SheetsStore = context.application.bot_data["store"]
    form_data = dict(context.user_data.get("creator_form", {}))
    actor = _actor(update)
    creator_id = await asyncio.to_thread(store.add_creator, form_data, actor, False)

    context.user_data.pop("creator_form", None)
    context.user_data.pop("creator_step", None)
    await query.edit_message_text(
        f"Готово. Блогер добавлен в отчет: <b>{creator_id}</b>",
        parse_mode=ParseMode.HTML,
    )
    _schedule_background_sync(context, query.message.chat_id, "после добавления блогера")
    await query.message.reply_text(
        "Запустил обновление постов и отчета в фоне.",
        reply_markup=await _main_menu(update, context),
    )
    return ConversationHandler.END


async def find_creator(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_access(update, context):
        return

    query = " ".join(context.args).strip()
    if not query:
        await update.effective_message.reply_text(
            "Напишите запрос: /find_creator имя, телефон, username или CR-000001",
            reply_markup=await _main_menu(update, context),
        )
        return

    await _send_find_results(update, context, query)


async def _send_find_results(update: Update, context: ContextTypes.DEFAULT_TYPE, query: str) -> None:
    store: SheetsStore = context.application.bot_data["store"]
    matches = await asyncio.to_thread(store.find_creators, query, False)
    if not matches:
        await update.effective_message.reply_text(
            "Ничего не нашел.",
            reply_markup=await _main_menu(update, context),
        )
        return

    for match in matches[:5]:
        await update.effective_message.reply_text(
            creator_card(match["creator"], match["accounts"]),
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
    if len(matches) > 5:
        await update.effective_message.reply_text(f"Показал первые 5 из {len(matches)} совпадений.")
    await update.effective_message.reply_text(
        "Готово.",
        reply_markup=await _main_menu(update, context),
    )


async def _bind_selected_post_account(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> None:
    item = context.user_data.get("link_selected_post_account")
    if not item:
        await update.effective_message.reply_text(
            "Сначала выберите аккаунт через «Привязать посты».",
            reply_markup=await _main_menu(update, context),
        )
        return

    if text.strip().lower() in {"создать", "новый", "нового", "create"}:
        await _create_creator_for_selected_post_account(update, context, item)
        return

    store: SheetsStore = context.application.bot_data["store"]
    creator_id = text.strip().upper()
    if not re.fullmatch(r"CR-\d{6}", creator_id):
        matches = await asyncio.to_thread(store.find_creators, text, False)
        if not matches:
            context.user_data["pending_menu_action"] = "bind_post_account"
            await update.effective_message.reply_text(
                "Не нашел блогера. Напишите точный ID вида <code>CR-000001</code> или слово <code>создать</code>.",
                parse_mode=ParseMode.HTML,
                reply_markup=ReplyKeyboardRemove(),
            )
            return
        if len(matches) > 1:
            context.user_data["pending_menu_action"] = "bind_post_account"
            lines = ["Нашел несколько блогеров. Напишите нужный ID:"]
            for match in matches[:7]:
                creator = match["creator"]
                lines.append(
                    f"• <code>{escape(str(creator.get('creator_id', '')))}</code> "
                    f"{escape(' '.join(str(creator.get(k, '')).strip() for k in ['last_name', 'first_name', 'middle_name']).strip())}"
                )
            await update.effective_message.reply_text(
                "\n".join(lines),
                parse_mode=ParseMode.HTML,
                reply_markup=ReplyKeyboardRemove(),
            )
            return
        creator_id = str(matches[0]["creator"].get("creator_id", "")).strip()

    await _bind_post_account_to_creator(update, context, item, creator_id)


async def _bind_post_account_to_creator(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    item: dict[str, object],
    creator_id: str,
) -> None:
    store: SheetsStore = context.application.bot_data["store"]
    service = str(item.get("service", "")).strip()
    account = str(item.get("account", "")).strip()
    ok = await asyncio.to_thread(store.bind_post_account_to_creator, creator_id, service, account, _actor(update))
    if not ok:
        context.user_data["pending_menu_action"] = "bind_post_account"
        await update.effective_message.reply_text(
            "Не получилось привязать. Проверьте ID блогера и попробуйте еще раз.",
            reply_markup=ReplyKeyboardRemove(),
        )
        return

    context.user_data.pop("link_selected_post_account", None)
    _schedule_background_sync(context, update.effective_message.chat_id, "после привязки аккаунта из постов")
    await update.effective_message.reply_text(
        f"Готово. <b>{escape(account)}</b> ({escape(service)}) привязан к <code>{escape(creator_id)}</code>.\n"
        "Запустил пересчет постов в фоне.",
        parse_mode=ParseMode.HTML,
        reply_markup=await _main_menu(update, context),
    )


async def _create_creator_for_selected_post_account(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    item: dict[str, object],
) -> None:
    store: SheetsStore = context.application.bot_data["store"]
    service = str(item.get("service", "")).strip()
    account = str(item.get("account", "")).strip()
    creator_id = await asyncio.to_thread(store.create_creator_from_post_account, service, account, _actor(update))
    context.user_data.pop("link_selected_post_account", None)
    _schedule_background_sync(context, update.effective_message.chat_id, "после создания блогера из постов")
    await update.effective_message.reply_text(
        f"Создал блогера <code>{escape(creator_id)}</code> и привязал аккаунт <b>{escape(account)}</b>.\n"
        "Запустил пересчет постов в фоне. Потом можно дописать телефон и ссылки.",
        parse_mode=ParseMode.HTML,
        reply_markup=await _main_menu(update, context),
    )


async def edit_creator(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_access(update, context):
        return

    text = " ".join(context.args).strip()
    if not text:
        await update.effective_message.reply_text(
            "Формат:\n"
            "/edit_creator CR-000001 phone +79990000000\n\n"
            "Соцсеть:\n"
            "/set_account CR-000001 | Instagram | 1 | ссылка/username | login@email.com | password_ref",
            reply_markup=await _main_menu(update, context),
        )
        return

    await _apply_edit_text(update, context, text)


async def set_account(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_access(update, context):
        return

    text = " ".join(context.args).strip()
    if not text:
        await update.effective_message.reply_text(
            "Формат:\n/set_account CR-000001 | Instagram | 1 | ссылка/username | login@email.com | password_ref\n\n"
            "Слот: 1 или 2. Если слот не указать, бот обновит найденный аккаунт или займет свободный слот.",
            reply_markup=await _main_menu(update, context),
        )
        return

    await _apply_account_text(update, context, text)


async def _apply_edit_text(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> None:
    if "|" in text:
        await _apply_account_text(update, context, text)
        return

    parts = text.split(maxsplit=2)
    if len(parts) < 3:
        await update.effective_message.reply_text(
            "Не понял изменение. Пример: CR-000001 phone +79990000000",
            reply_markup=await _main_menu(update, context),
        )
        return

    creator_id, field, value = parts
    field = _field_alias(field)
    store: SheetsStore = context.application.bot_data["store"]
    updated = await asyncio.to_thread(store.update_creator_field, creator_id, field, value, _actor(update), False)

    if not updated:
        await update.effective_message.reply_text(
            "Не получилось изменить. Проверьте ID и название поля.",
            reply_markup=await _main_menu(update, context),
        )
        return

    await update.effective_message.reply_text(
        f"Готово. {creator_id}: поле {field} обновлено.",
        reply_markup=await _main_menu(update, context),
    )
    _schedule_background_report(context, update.effective_message.chat_id, "после изменения блогера")


async def _apply_account_text(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> None:
    parts = [part.strip() for part in text.split("|")]
    if len(parts) < 3:
        await update.effective_message.reply_text(
            "Не понял соцсеть. Формат: CR-000001 | Instagram | 1 | ссылка/username | login@email.com | password_ref",
            reply_markup=await _main_menu(update, context),
        )
        return

    creator_id = parts[0]
    platform = parts[1]
    slot, profile, login, password_ref, source_account_name = _parse_account_command(parts[2:])

    if not profile:
        await update.effective_message.reply_text(
            "Не вижу ссылку или username аккаунта. Пример: CR-000001 | Instagram | 2 | https://instagram.com/name | login@email.com | password_ref",
            reply_markup=await _main_menu(update, context),
        )
        return

    store: SheetsStore = context.application.bot_data["store"]
    updated = await asyncio.to_thread(
        store.upsert_creator_account,
        creator_id,
        platform,
        profile,
        login,
        password_ref,
        _actor(update),
        source_account_name,
        slot,
        False,
    )

    if not updated:
        await update.effective_message.reply_text(
            "Не получилось сохранить соцсеть. Проверьте ID и платформу: TikTok, Instagram или VK.",
            reply_markup=await _main_menu(update, context),
        )
        return

    await update.effective_message.reply_text(
        f"Готово. {platform} {slot or ''} для {creator_id} обновлен. Имя/алиас профиля подтянут автоматически, если соцсеть отдала страницу.",
        reply_markup=await _main_menu(update, context),
    )
    _schedule_background_sync(context, update.effective_message.chat_id, "после изменения аккаунта")


async def _apply_quick_add_text(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> None:
    data, errors = _parse_quick_creator(text)
    if errors:
        await update.effective_message.reply_text(
            "Не хватает данных:\n" + "\n".join(f"• {escape(error)}" for error in errors) + "\n\n" + _quick_add_prompt(),
            parse_mode=ParseMode.HTML,
            reply_markup=await _main_menu(update, context),
            disable_web_page_preview=True,
        )
        return

    store: SheetsStore = context.application.bot_data["store"]
    creator_id = await asyncio.to_thread(store.add_creator, data, _actor(update), False)
    await update.effective_message.reply_text(
        f"Готово. Блогер добавлен: <b>{creator_id}</b>\n"
        "Аккаунты разложены по слотам, имена профилей подтянутся автоматически из ссылок.",
        parse_mode=ParseMode.HTML,
        reply_markup=await _main_menu(update, context),
        disable_web_page_preview=True,
    )
    _schedule_background_sync(context, update.effective_message.chat_id, "после быстрой анкеты")


async def restore_creator(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_access(update, context):
        return

    query = " ".join(context.args).strip()
    if not query:
        await update.effective_message.reply_text(
            "Напишите запрос: /restore_creator имя, телефон, username или CR-000001",
            reply_markup=await _main_menu(update, context),
        )
        return

    await _send_restore_results(update, context, query)


async def _send_restore_results(update: Update, context: ContextTypes.DEFAULT_TYPE, query: str) -> None:
    store: SheetsStore = context.application.bot_data["store"]
    matches = await asyncio.to_thread(store.find_creators, query, False)
    archived_matches = [match for match in matches if match["creator"].get("status") == "archived"]

    if not archived_matches:
        await update.effective_message.reply_text(
            "В архиве ничего не нашел по этому запросу.",
            reply_markup=await _main_menu(update, context),
        )
        return

    rows = []
    for match in archived_matches[:10]:
        creator = match["creator"]
        creator_id = str(creator.get("creator_id", ""))
        label = f"{creator_id} · {creator.get('last_name', '')} {creator.get('first_name', '')}".strip()
        rows.append([InlineKeyboardButton(label[:64], callback_data=f"restore:{creator_id}")])
    rows.append([InlineKeyboardButton("Отменить", callback_data="restore_cancel:none")])

    await update.effective_message.reply_text(
        "Выберите, кого восстановить в активный отчет:",
        reply_markup=InlineKeyboardMarkup(rows),
    )


async def delete_creator(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _require_access(update, context):
        return

    query = " ".join(context.args).strip()
    if not query:
        await update.effective_message.reply_text(
            "Напишите запрос: /delete_creator имя, телефон, username или CR-000001",
            reply_markup=await _main_menu(update, context),
        )
        return

    await _send_delete_results(update, context, query)


async def _send_delete_results(update: Update, context: ContextTypes.DEFAULT_TYPE, query: str) -> None:
    store: SheetsStore = context.application.bot_data["store"]
    matches = await asyncio.to_thread(store.find_creators, query, True)
    if not matches:
        await update.effective_message.reply_text(
            "Активного блогера по этому запросу не нашел.",
            reply_markup=await _main_menu(update, context),
        )
        return

    if len(matches) > 1:
        rows = []
        for match in matches[:10]:
            creator = match["creator"]
            creator_id = str(creator.get("creator_id", ""))
            label = f"{creator_id} · {creator.get('last_name', '')} {creator.get('first_name', '')}".strip()
            rows.append([InlineKeyboardButton(label[:64], callback_data=f"archive:{creator_id}")])
        rows.append([InlineKeyboardButton("Отменить", callback_data="archive_cancel:none")])
        await update.effective_message.reply_text(
            "Нашел несколько совпадений. Выберите, кого убрать из активного отчета:",
            reply_markup=InlineKeyboardMarkup(rows),
        )
        return

    creator = matches[0]["creator"]
    creator_id = str(creator.get("creator_id", ""))
    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Убрать из отчета", callback_data=f"archive:{creator_id}")],
            [InlineKeyboardButton("Отменить", callback_data="archive_cancel:none")],
        ]
    )
    await update.effective_message.reply_text(
        creator_card(creator, matches[0]["accounts"]),
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
        reply_markup=keyboard,
    )


async def access_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await _answer_callback(query)

    if not await _is_owner(update, context):
        await _answer_callback(query, "Только главный админ может выдавать роль менеджера.", show_alert=True)
        return

    action, telegram_id_text = query.data.split(":", 1)
    approved = action == "access_approve"
    telegram_id = int(telegram_id_text)
    store: SheetsStore = context.application.bot_data["store"]
    record = await asyncio.to_thread(store.review_access_request, telegram_id, approved, _actor(update))
    _drop_access_cache(context.application, telegram_id)

    if not record:
        await query.edit_message_text("Заявка не найдена.")
        return

    applicant_chat_id = record.get("chat_id") or record.get("telegram_id")
    applicant_text = (
        "Роль менеджера выдана. Вы можете добавлять, удалять и редактировать блогеров, смотреть статистику и отчет."
        if approved
        else "Заявка на роль менеджера отклонена."
    )
    if applicant_chat_id:
        try:
            await context.bot.send_message(
                chat_id=applicant_chat_id,
                text=applicant_text,
                reply_markup=_main_menu_markup(is_owner=False) if approved else ReplyKeyboardRemove(),
            )
        except TelegramError as exc:
            _log_send_failure("Could not notify applicant", applicant_chat_id, exc)

    status = "одобрена, роль менеджера выдана" if approved else "отклонена"
    await query.edit_message_text(
        f"Заявка {escape(str(record.get('request_id', '')))} {status}.\n\n{_access_request_text(record)}",
        parse_mode=ParseMode.HTML,
    )


async def restore_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await _answer_callback(query)

    if query.data.startswith("restore_cancel"):
        await query.edit_message_text("Восстановление отменено.")
        await query.message.reply_text(
            "Меню снова на месте.",
            reply_markup=await _main_menu(update, context),
        )
        return

    if not await _require_access(update, context):
        await query.edit_message_text("Нет доступа к этой команде.")
        return

    _, creator_id = query.data.split(":", 1)
    store: SheetsStore = context.application.bot_data["store"]
    restored = await asyncio.to_thread(store.restore_creator, creator_id, _actor(update), False)
    if not restored:
        await query.edit_message_text("Не нашел такую запись.")
        return

    await query.edit_message_text(f"Готово. {creator_id} восстановлен в активный отчет.")
    _schedule_background_report(context, query.message.chat_id, "после восстановления блогера")
    await query.message.reply_text(
        "Меню снова на месте.",
        reply_markup=await _main_menu(update, context),
    )


async def archive_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await _answer_callback(query)

    if query.data.startswith("archive_cancel"):
        await query.edit_message_text("Удаление отменено.")
        return

    if not await _require_access(update, context):
        await query.edit_message_text("Нет доступа к этой команде.")
        return

    _, creator_id = query.data.split(":", 1)
    store: SheetsStore = context.application.bot_data["store"]
    archived = await asyncio.to_thread(store.archive_creator, creator_id, _actor(update), False)
    if not archived:
        await query.edit_message_text("Не нашел такую запись. Возможно, ее уже удалили.")
        return

    await query.edit_message_text(f"Готово. {creator_id} убран из активного отчета.")
    _schedule_background_report(context, query.message.chat_id, "после удаления блогера")
    await query.message.reply_text(
        "Меню снова на месте.",
        reply_markup=await _main_menu(update, context),
    )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.pop("creator_form", None)
    context.user_data.pop("creator_step", None)
    context.user_data.pop("self_creator_form", None)
    context.user_data.pop("self_creator_step", None)
    context.user_data.pop("self_creator_mode", None)
    context.user_data.pop("self_creator_edit_id", None)
    context.user_data.pop("pending_menu_action", None)
    reply_markup = await _main_menu(update, context) if await _has_access(update, context) else ReplyKeyboardRemove()
    await update.effective_message.reply_text(
        "Ок, отменил.",
        reply_markup=reply_markup,
    )
    return ConversationHandler.END


async def _ask_current_field(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    step = int(context.user_data.get("creator_step", 0))
    field = FORM_FIELDS[step]
    prefix = f"Шаг {step + 1}/{len(FORM_FIELDS)}"
    required = "обязательно" if field.required else "можно пропустить"
    await update.effective_message.reply_text(
        f"{prefix}. {field.prompt} ({required})",
        reply_markup=_field_keyboard(field.required),
    )


async def _ask_self_creator_field(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    fields = _self_creator_fields()
    step = int(context.user_data.get("self_creator_step", 0))
    field = fields[step]
    prefix = f"Шаг {step + 1}/{len(fields)}"
    edit_mode = context.user_data.get("self_creator_mode") == "edit"
    required = "обязательно" if field.required and not edit_mode else "можно пропустить"
    current = ""
    if edit_mode:
        value = _self_current_field_value(context.user_data.get("self_creator_form", {}), field.key)
        if value:
            current = f"\nСейчас: <code>{escape(value[:300])}</code>\nНапишите новое значение или нажмите «Пропустить»."
    hint = _self_field_hint(field.key)
    await update.effective_message.reply_text(
        f"{prefix}. {field.prompt} ({required}){current}{hint}",
        parse_mode=ParseMode.HTML,
        reply_markup=_field_keyboard(field.required and not edit_mode),
    )


def _self_field_hint(field_key: str) -> str:
    if field_key == "telegram_username":
        return "\nЕсли Telegram ник уже есть у аккаунта, можно нажать «Пропустить»: бот подставит его сам."
    if field_key in SELF_ACCOUNT_FIELD_MAP:
        hint = "\nФормат: <code>ссылка | логин | пароль</code>. Можно с новых строк: ссылка, логин, пароль."
        if field_key.endswith("_2"):
            hint += "\nЕсли второго аккаунта пока нет, нажмите «Пропустить». Потом его можно добавить через /edit_mydata."
        return hint
    return ""


def _creator_account_ownership_notice() -> str:
    return (
        "<b>Важно</b>\n"
        "Все аккаунты, предоставленные вам или созданные вами для создания контента, "
        "являются собственностью бренда <b>11i Professional</b>.\n\n"
        "Вы согласны?"
    )


def _self_creator_fields():
    return SELF_FORM_FIELDS


def _self_current_field_value(form_data: object, field_key: str) -> str:
    if not isinstance(form_data, dict):
        return ""
    if field_key not in SELF_ACCOUNT_FIELD_MAP:
        return str(form_data.get(field_key, "") or "").strip()

    profile_key, login_key, password_key = SELF_ACCOUNT_FIELD_MAP[field_key]
    parts = [
        str(form_data.get(profile_key, "") or "").strip(),
        str(form_data.get(login_key, "") or "").strip(),
        str(form_data.get(password_key, "") or "").strip(),
    ]
    return " | ".join(part for part in parts if part)


def _parse_account_bundle(value: str) -> tuple[str, str, str]:
    text = value.strip()
    if not text:
        return "", "", ""

    profile = ""
    login = ""
    password_ref = ""
    loose_parts: list[str] = []

    lines = [line.strip() for line in text.replace("\r\n", "\n").split("\n") if line.strip()]
    if len(lines) == 1 and ("|" in lines[0] or ";" in lines[0]):
        loose_parts = [part.strip() for part in re.split(r"\s*[|;]\s*", lines[0]) if part.strip()]
    else:
        for line in lines:
            parsed = False
            if ":" in line:
                label, raw = line.split(":", 1)
                key = label.strip().lower()
                item = raw.strip()
                if any(marker in key for marker in ("ссыл", "проф", "акк", "url", "username", "ник")):
                    profile = item
                    parsed = True
                elif any(marker in key for marker in ("логин", "login", "email", "почт")):
                    login = item
                    parsed = True
                elif any(marker in key for marker in ("парол", "pass", "password", "доступ")):
                    password_ref = item
                    parsed = True
            if not parsed:
                loose_parts.append(line)

    if loose_parts:
        if not profile:
            profile = loose_parts[0]
        if len(loose_parts) > 1 and not login:
            login = loose_parts[1]
        if len(loose_parts) > 2 and not password_ref:
            password_ref = "\n".join(loose_parts[2:]).strip()

    return profile.strip(), login.strip(), password_ref.strip()


def _normalize_telegram_username_input(value: str) -> str:
    text = value.strip()
    if not text:
        return ""
    lowered = text.lower()
    if lowered in {"-", "нет", "не знаю", "no", "none"}:
        return ""

    match = re.search(r"(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z0-9_]{5,32})", text, re.IGNORECASE)
    if match:
        return f"@{match.group(1)}"
    match = re.search(r"@([A-Za-z0-9_]{5,32})", text)
    if match:
        return f"@{match.group(1)}"
    if re.fullmatch(r"[A-Za-z0-9_]{5,32}", text):
        return f"@{text}"
    return text


def _self_creator_data_with_telegram(update: Update, form_data: dict[str, str]) -> dict[str, str]:
    data = dict(form_data)
    user = update.effective_user
    if user:
        data["telegram_id"] = str(user.id)
        data["telegram_username"] = _normalize_telegram_username_input(str(data.get("telegram_username") or ""))
        if not data["telegram_username"] and user.username:
            data["telegram_username"] = f"@{user.username}"
        note = f"Самозаполнение в Telegram: {user.full_name}"
        if user.username:
            note += f" (@{user.username})"
        comment = str(data.get("comment") or "").strip()
        data["comment"] = comment if note in comment else f"{comment}\n{note}".strip()
    return data


async def _find_own_creator(update: Update, context: ContextTypes.DEFAULT_TYPE) -> dict[str, object] | None:
    user = update.effective_user
    if not user:
        return None
    store: SheetsStore = context.application.bot_data["store"]
    return await asyncio.to_thread(store.find_creator_by_telegram, user.id, user.username)


def _self_creator_form_from_match(match: dict[str, object]) -> dict[str, str]:
    creator = match.get("creator", {})
    accounts = sorted(match.get("accounts", []) or [], key=lambda item: (
        str(item.get("platform", "")).lower(),
        str(item.get("slot", "") or "1"),
    ))
    data = {
        "last_name": str(creator.get("last_name", "") or ""),
        "first_name": str(creator.get("first_name", "") or ""),
        "middle_name": str(creator.get("middle_name", "") or ""),
        "creator_type": str(creator.get("creator_type", "") or "real"),
        "phone": str(creator.get("phone", "") or ""),
        "telegram_id": str(creator.get("telegram_id", "") or ""),
        "telegram_username": str(creator.get("telegram_username", "") or ""),
        "comment": str(creator.get("comment", "") or ""),
    }
    key_by_platform_slot = {
        (platform.lower(), str(slot)): (profile_key, login_key, password_key)
        for platform, profile_key, login_key, password_key, slot in ACCOUNT_PLATFORMS
    }
    for account in accounts:
        platform = str(account.get("platform", "")).lower()
        slot = str(account.get("slot", "") or "1")
        keys = key_by_platform_slot.get((platform, slot))
        if not keys:
            continue
        profile_key, login_key, password_key = keys
        data[profile_key] = str(account.get("profile_url_or_username", "") or "")
        data[login_key] = str(account.get("login_email", "") or "")
        data[password_key] = str(account.get("password_ref", "") or "")
    return data


async def _send_public_start_options(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Заполнить анкету блогера", callback_data="creator_intake:start")],
            [InlineKeyboardButton("Я менеджер, отправить заявку", callback_data="access_request:create")],
        ]
    )
    await update.effective_message.reply_text(
        "Привет. Если вы блогер, заполните короткую анкету здесь в личке.\n\n"
        "Подсказки:\n"
        "/anketa - заполнить анкету\n"
        "/mydata - посмотреть свои данные\n"
        "/edit_mydata - изменить свои данные\n"
        "/cancel - отменить заполнение\n\n"
        "Аккаунт можно отправлять одной строкой: ссылка | логин | пароль.\n"
        "Второй Instagram/TikTok/VK можно оставить пустым и добавить позже через /edit_mydata.\n\n"
        "Если вы сотрудник команды, отправьте заявку на роль менеджера через /manager или /менеджер.",
        reply_markup=keyboard,
    )


async def _send_group_blogger_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    username = await _bot_username(context)
    bot_mention = f"@{username}" if username else "бота"
    group_command = f"/anketa@{username}" if username else "/anketa"
    url = f"https://t.me/{username}?start=creator" if username else "https://t.me/"
    keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("Заполнить анкету в личке", url=url)]])
    await update.effective_message.reply_text(
        "<b>Привет! Я бот для анкет блогеров.</b>\n\n"
        "Чтобы заполнить данные, нажмите кнопку ниже и откройте личку с ботом.\n\n"
        f"Если кнопка не открылась: нажмите на {escape(bot_mention)} и отправьте <code>/anketa</code>.\n"
        f"Можно также написать в группе: <code>{escape(group_command)}</code>\n\n"
        "Что умеет бот в личке:\n"
        "<code>/anketa</code> - заполнить анкету\n"
        "<code>/mydata</code> - посмотреть свои данные\n"
        "<code>/edit_mydata</code> - изменить свои данные\n"
        "<code>/cancel</code> - отменить заполнение\n\n"
        "Аккаунты отправляйте одной строкой: <code>ссылка | логин | пароль</code>.\n"
        "Логины и пароли отправляйте только в личке с ботом. Вторые аккаунты можно пропустить и добавить позже.\n\n"
        "Менеджеры команды могут написать боту в личку <code>/manager</code> или <code>/менеджер</code>, чтобы отправить заявку на рабочее меню.",
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard,
        disable_web_page_preview=True,
    )


async def _send_creator_private_link(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    payload: str = "creator",
    button_text: str = "Заполнить анкету в личке",
    intro: str = "Анкету лучше заполнить в личке с ботом, чтобы логины и пароли не попали в общий чат.",
) -> None:
    username = await _bot_username(context)
    url = f"https://t.me/{username}?start={payload}" if username else "https://t.me/"
    keyboard = InlineKeyboardMarkup([[InlineKeyboardButton(button_text, url=url)]])
    await update.effective_message.reply_text(
        f"{intro}\n\n"
        "Команды для блогера:\n"
        "/anketa - заполнить анкету\n"
        "/mydata - посмотреть свои данные\n"
        "/edit_mydata - изменить свои данные\n"
        "/cancel - отменить заполнение\n\n"
        "Второй Instagram/TikTok/VK можно оставить пустым и добавить позже через /edit_mydata.\n\n"
        "Нажмите кнопку ниже.",
        reply_markup=keyboard,
    )


async def _notify_creator_submission(
    context: ContextTypes.DEFAULT_TYPE,
    creator_id: str,
    data: dict[str, str],
    user,
) -> None:
    store: SheetsStore = context.application.bot_data["store"]
    chat_ids = await asyncio.to_thread(store.admin_chat_ids)
    if not chat_ids:
        return

    username = f"@{user.username}" if user and user.username else "-"
    full_name = " ".join(
        str(data.get(key, "")).strip()
        for key in ["last_name", "first_name", "middle_name"]
        if str(data.get(key, "")).strip()
    )
    text = (
        "<b>Новая анкета блогера</b>\n"
        f"ID: <code>{escape(creator_id)}</code>\n"
        f"ФИО: {escape(full_name or 'без имени')}\n"
        f"Телефон: {escape(str(data.get('phone') or '-'))}\n"
        f"Telegram: {escape(username)}\n\n"
        "Полные данные уже в таблице."
    )
    for chat_id in chat_ids:
        try:
            await context.bot.send_message(chat_id=chat_id, text=text, parse_mode=ParseMode.HTML)
        except TelegramError as exc:
            _log_send_failure("Could not notify creator submission", chat_id, exc)


async def _notify_creator_update(
    context: ContextTypes.DEFAULT_TYPE,
    creator_id: str,
    data: dict[str, str],
    user,
) -> None:
    store: SheetsStore = context.application.bot_data["store"]
    chat_ids = await asyncio.to_thread(store.admin_chat_ids)
    if not chat_ids:
        return

    username = f"@{user.username}" if user and user.username else "-"
    full_name = " ".join(
        str(data.get(key, "")).strip()
        for key in ["last_name", "first_name", "middle_name"]
        if str(data.get(key, "")).strip()
    )
    text = (
        "<b>Блогер обновил свои данные</b>\n"
        f"ID: <code>{escape(creator_id)}</code>\n"
        f"ФИО: {escape(full_name or 'без имени')}\n"
        f"Телефон: {escape(str(data.get('phone') or '-'))}\n"
        f"Telegram: {escape(username)}\n\n"
        "Обновленная анкета уже в таблице."
    )
    for chat_id in chat_ids:
        try:
            await context.bot.send_message(chat_id=chat_id, text=text, parse_mode=ParseMode.HTML)
        except TelegramError as exc:
            _log_send_failure("Could not notify creator update", chat_id, exc)


async def _bot_username(context: ContextTypes.DEFAULT_TYPE) -> str:
    username = getattr(context.bot, "username", None)
    if username:
        return str(username)
    me = await context.bot.get_me()
    return str(me.username or "")


def _log_send_failure(action: str, chat_id: object, exc: TelegramError) -> None:
    message = str(exc)
    if "Chat not found" in message:
        logger.info("%s to %s skipped: %s", action, chat_id, exc)
        return
    logger.warning("%s to %s failed: %s", action, chat_id, exc)


def _is_private_chat(update: Update) -> bool:
    chat = update.effective_chat
    return bool(chat and chat.type == "private")


async def _notify_access_request(context: ContextTypes.DEFAULT_TYPE, request: dict[str, object]) -> bool:
    store: SheetsStore = context.application.bot_data["store"]
    chat_ids = await asyncio.to_thread(store.admin_chat_ids)
    if not chat_ids:
        return False

    text = _access_request_text(request)
    keyboard = _access_keyboard(request)
    sent = False
    for chat_id in chat_ids:
        try:
            await context.bot.send_message(
                chat_id=chat_id,
                text=text,
                parse_mode=ParseMode.HTML,
                reply_markup=keyboard,
            )
            sent = True
        except TelegramError as exc:
            _log_send_failure("Could not send access request", chat_id, exc)
    return sent


async def _main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> ReplyKeyboardMarkup:
    return _main_menu_markup(is_owner=await _is_owner(update, context))


def _main_menu_markup(is_owner: bool) -> ReplyKeyboardMarkup:
    rows = [
        [BTN_QUICK_ADD, BTN_ADD],
        [BTN_CREATORS, BTN_FIND],
        [BTN_LINK_POSTS, BTN_REPORT],
        [BTN_TOP, BTN_INACTIVE],
        [BTN_SYNC, BTN_ISSUES],
        [BTN_EDIT, BTN_DELETE],
        [BTN_HELP],
    ]

    if is_owner:
        rows.append([BTN_BACKUP, BTN_REQUESTS])
        rows.append([BTN_RESTORE, BTN_MY_ID])
    else:
        rows.append([BTN_RESTORE, BTN_MY_ID])

    return ReplyKeyboardMarkup(
        rows,
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Выберите действие",
    )


def _access_request_text(request: dict[str, object]) -> str:
    username = str(request.get("username") or "").strip()
    username_text = f"@{username}" if username else "-"
    return (
        "<b>Заявка на роль менеджера</b>\n"
        f"ID заявки: <code>{escape(str(request.get('request_id', '')))}</code>\n"
        f"Telegram ID: <code>{escape(str(request.get('telegram_id', '')))}</code>\n"
        f"Username: {escape(username_text)}\n"
        f"Имя: {escape(str(request.get('full_name', '') or '-'))}\n"
        f"Статус: {escape(str(request.get('status', '') or '-'))}\n\n"
        "После одобрения: добавление, удаление и редактирование блогеров, статистика, отчет, новые ссылки. "
        "Без доступа к заявкам, аудиту и бэкапам."
    )


def _access_keyboard(request: dict[str, object]) -> InlineKeyboardMarkup:
    telegram_id = str(request.get("telegram_id", "")).strip()
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Одобрить", callback_data=f"access_approve:{telegram_id}"),
                InlineKeyboardButton("Отклонить", callback_data=f"access_deny:{telegram_id}"),
            ]
        ]
    )


def _field_keyboard(required: bool):
    if required:
        return ReplyKeyboardRemove()
    return ReplyKeyboardMarkup([["Пропустить"]], resize_keyboard=True, one_time_keyboard=True)


def _is_skip(value: str) -> bool:
    return value.strip().lower() in {"-", "skip", "пропустить", "нет", "не знаю"}


def _parse_account_command(parts: list[str]) -> tuple[str, str, str, str, str]:
    if not parts:
        return "", "", "", "", ""

    slot = ""
    source_account_name = ""
    rest = parts[:]

    first = rest[0].strip()
    parsed_slot = _parse_slot(first)
    if parsed_slot:
        slot = parsed_slot
        rest = rest[1:]

    if not rest:
        return slot, "", "", "", source_account_name

    if not slot and len(rest) >= 2 and _looks_like_profile(rest[1]) and not _looks_like_profile(rest[0]):
        source_account_name = rest[0]
        profile = rest[1]
        login = rest[2] if len(rest) > 2 else ""
        password_ref = rest[3] if len(rest) > 3 else ""
        return slot, profile, login, password_ref, source_account_name

    profile = rest[0]
    login = rest[1] if len(rest) > 1 else ""
    password_ref = rest[2] if len(rest) > 2 else ""
    source_account_name = rest[3] if len(rest) > 3 else ""
    return slot, profile, login, password_ref, source_account_name


def _parse_slot(value: str) -> str:
    text = value.strip().lower().replace("slot", "").replace("слот", "").replace("#", "").strip()
    return text if text in {"1", "2"} else ""


def _looks_like_profile(value: str) -> bool:
    text = value.strip().lower()
    if not text:
        return False
    if text.startswith(("http://", "https://", "@")):
        return True
    if any(domain in text for domain in ["instagram.com", "tiktok.com", "vk.com", "vk.ru"]):
        return True
    if "/" in text:
        return True
    return False


async def _get_dashboard_metrics(context: ContextTypes.DEFAULT_TYPE) -> dict[str, object]:
    application = context.application
    now = time.monotonic()
    cached = application.bot_data.get("dashboard_metrics_cache")
    if cached and now < cached["expires_at"]:
        return dict(cached["value"])

    _ensure_dashboard_refresh(application)
    if cached:
        metrics = dict(cached["value"])
        metrics["stale"] = True
        return metrics
    return _empty_dashboard_metrics()


def _ensure_dashboard_refresh(application: Application) -> None:
    task = application.bot_data.get("dashboard_metrics_task")
    if task and not task.done():
        return
    application.bot_data["dashboard_metrics_task"] = application.create_task(_refresh_dashboard_metrics(application))


async def _refresh_dashboard_metrics(application: Application) -> None:
    store: SheetsStore = application.bot_data["store"]
    try:
        metrics = await asyncio.to_thread(store.dashboard_metrics)
    except Exception:
        logger.exception("Dashboard metrics refresh failed")
        return
    application.bot_data["dashboard_metrics_cache"] = {
        "expires_at": time.monotonic() + DASHBOARD_CACHE_TTL_SECONDS,
        "value": metrics,
    }


def _invalidate_dashboard_cache(application: Application) -> None:
    application.bot_data.pop("dashboard_metrics_cache", None)
    _ensure_dashboard_refresh(application)


def _empty_dashboard_metrics() -> dict[str, object]:
    return {
        "active_creators": "обновляю",
        "archived_creators": "обновляю",
        "ai_creators": "обновляю",
        "real_creators": "обновляю",
        "active_accounts": 0,
        "expected_accounts": 0,
        "source_sheet": "обновляю",
        "source_posts": "обновляю",
        "matched_posts": "обновляю",
        "unmatched_posts": "обновляю",
        "stats_rows": "обновляю",
        "pending_requests": "обновляю",
        "last_stats_update": "обновляю",
        "loading": True,
    }


def _dashboard_text(metrics: dict[str, object]) -> str:
    if metrics.get("loading"):
        return (
            "<b>Панель креаторов</b>\n\n"
            "Меню готово. Цифры по таблице обновляются в фоне, чтобы бот не тормозил на кнопках."
        )

    active_accounts = int(metrics.get("active_accounts") or 0)
    expected_accounts = int(metrics.get("expected_accounts") or 0)
    account_text = f"{active_accounts}/{expected_accounts}" if expected_accounts else str(active_accounts)
    last_update = str(metrics.get("last_stats_update") or "еще не было")
    if metrics.get("stale"):
        last_update = f"{last_update} (обновляю)"
    source_sheet = str(metrics.get("source_sheet") or "не найден")
    return (
        "<b>Панель креаторов</b>\n\n"
        f"Блогеров в работе: <b>{metrics.get('active_creators')}</b>\n"
        f"Типы: 👤 <b>{metrics.get('real_creators')}</b> / 🤖 <b>{metrics.get('ai_creators')}</b>\n"
        f"Архив: <b>{metrics.get('archived_creators')}</b>\n"
        f"Аккаунтов заполнено: <b>{account_text}</b>\n\n"
        f"Лист с постами: <code>{escape(source_sheet)}</code>\n"
        f"Постов в источнике: <b>{metrics.get('source_posts')}</b>\n"
        f"Привязано к блогерам: <b>{metrics.get('matched_posts')}</b>\n"
        f"Без блогера: <b>{metrics.get('unmatched_posts')}</b>\n"
        f"Строк статистики: <b>{metrics.get('stats_rows')}</b>\n"
        f"Обновлено: <code>{escape(last_update)}</code>\n\n"
        "Самый простой путь: нажмите <b>Быстрая анкета</b>, вставьте данные одним сообщением, "
        "и бот сам обновит отчет."
    )


def _dashboard_keyboard(is_owner: bool) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton("⚡ Быстрая анкета", callback_data="menu:quick_add"),
            InlineKeyboardButton("➕ По шагам", callback_data="menu:add"),
        ],
        [
            InlineKeyboardButton("🔎 Найти", callback_data="menu:find"),
            InlineKeyboardButton("👥 Блогеры", callback_data="menu:creators"),
        ],
        [
            InlineKeyboardButton("✏️ Изменить", callback_data="menu:edit"),
            InlineKeyboardButton("📊 Таблица", callback_data="menu:report"),
        ],
        [
            InlineKeyboardButton("🔄 Обновить отчет", callback_data="menu:sync"),
            InlineKeyboardButton("🔗 Привязать посты", callback_data="menu:link_posts"),
        ],
        [
            InlineKeyboardButton("📈 Топ", callback_data="menu:top"),
            InlineKeyboardButton("🕒 Не выкладывали", callback_data="menu:inactive"),
        ],
        [
            InlineKeyboardButton("⚠️ Ошибки", callback_data="menu:issues"),
            InlineKeyboardButton("❓ Помощь", callback_data="menu:help"),
        ],
    ]
    if is_owner:
        rows.append(
            [
                InlineKeyboardButton("💾 Бэкап", callback_data="menu:backup"),
                InlineKeyboardButton("⏳ Заявки", callback_data="menu:requests"),
            ]
        )
    return InlineKeyboardMarkup(rows)


def _creators_list_text(rows: list[dict[str, object]]) -> str:
    if not rows:
        return "<b>Список блогеров</b>\n\nПока нет активных блогеров."

    lines = [
        "<b>Список блогеров</b>",
        "Тип можно поменять кнопками под списком: ИИ или реальный человек.\n",
    ]
    for index, row in enumerate(rows, start=1):
        creator_id = escape(str(row.get("creator_id", "")))
        name = escape(str(row.get("full_name") or "без имени"))
        creator_type = escape(str(row.get("creator_type_label") or "Реальный"))
        accounts = row.get("accounts_count", 0)
        posts = row.get("posts_7d", 0)
        views = row.get("views_7d", 0)
        lines.append(
            f"{index}. <code>{creator_id}</code> {name} · <b>{creator_type}</b> · "
            f"акк: <b>{accounts}/6</b> · 7д: <b>{posts}</b> постов, <b>{views}</b> просмотров"
        )
    return "\n".join(lines)


def _creators_list_keyboard(rows: list[dict[str, object]]) -> InlineKeyboardMarkup:
    buttons = []
    for index, row in enumerate(rows, start=1):
        creator_id = str(row.get("creator_id", "")).strip()
        if not creator_id:
            continue
        creator_type = str(row.get("creator_type", "")).strip().lower()
        ai_label = f"{index}. 🤖 Сделать ИИ"
        real_label = "👤 Сделать реальным"
        if creator_type == "ai":
            ai_label = f"{index}. ✅ ИИ"
        else:
            real_label = "✅ Реальный"
        buttons.append(
            [
                InlineKeyboardButton(ai_label, callback_data=f"creator_type:{creator_id}:ai"),
                InlineKeyboardButton(real_label, callback_data=f"creator_type:{creator_id}:real"),
            ]
        )
    buttons.append([InlineKeyboardButton("🔄 Обновить список", callback_data="menu:creators")])
    return InlineKeyboardMarkup(buttons)


def _top_text(top_7: list[dict[str, object]], top_30: list[dict[str, object]]) -> str:
    def section(title: str, rows: list[dict[str, object]]) -> list[str]:
        lines = [f"<b>{title}</b>"]
        if not rows:
            lines.append("Пока нет статистики.")
            return lines
        for index, row in enumerate(rows, start=1):
            lines.append(
                f"{index}. <code>{escape(str(row.get('creator_id', '')))}</code> "
                f"{escape(str(row.get('full_name') or 'без имени'))} · "
                f"просмотры: <b>{row.get('views', 0)}</b>, "
                f"посты: <b>{row.get('posts', 0)}</b>, "
                f"лайки: <b>{row.get('likes', 0)}</b>"
            )
        return lines

    return "\n".join(section("Топ за 7 дней", top_7) + [""] + section("Топ за 30 дней", top_30))


def _platform_label(service: str) -> str:
    normalized = service.strip().lower()
    if normalized in {"instagram", "inst", "insta", "ig", "инст", "инста", "инстаграм"}:
        return "ИНСТ"
    if normalized in {"tiktok", "tik tok", "tt", "тт", "тикток"}:
        return "ТТ"
    if normalized in {"vk", "вк", "vkontakte", "вконтакте"}:
        return "ВК"
    return service.strip() or "ПЛАТФОРМА"


def _compact_button_label(text: str, max_length: int = 58) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_length:
        return text
    return text[: max_length - 1].rstrip() + "…"


def _sync_result_text(result: dict[str, object]) -> str:
    if not result.get("ok"):
        return f"Не получилось пересчитать: {escape(str(result.get('error', 'unknown error')))}"
    return (
        "<b>Отчет обновлен</b>\n"
        f"Источник: <code>{escape(str(result.get('source_sheet', '')))}</code>\n"
        f"Постов прочитано: <b>{result.get('posts')}</b>\n"
        f"Привязано: <b>{result.get('linked')}</b>\n"
        f"Без блогера: <b>{result.get('unmatched')}</b>\n"
        f"Строк статистики: <b>{result.get('stats_rows')}</b>"
    )


def _quick_add_prompt() -> str:
    return (
        "<b>Быстрая анкета</b>\n\n"
        "Скопируйте шаблон, замените данные и отправьте одним сообщением:\n\n"
        "<code>"
        "Фамилия: Иванова\n"
        "Имя: Мария\n"
        "Отчество: Сергеевна\n"
        "Телефон: +79990000000\n"
        "Telegram: @username\n"
        "Тип блогера: \n"
        "(если ИИ-блогер, напишите ИИ; если реальный человек, оставьте пусто)\n\n"
        "Instagram 1: https://instagram.com/name1\n"
        "Логин Instagram 1: login1@mail.com\n"
        "Пароль Instagram 1: ссылка или пароль\n"
        "Instagram 2: https://instagram.com/name2\n"
        "Логин Instagram 2: login2@mail.com\n"
        "Пароль Instagram 2: ссылка или пароль\n\n"
        "TikTok 1: https://www.tiktok.com/@name1\n"
        "Логин TikTok 1: login\n"
        "Пароль TikTok 1: ссылка или пароль\n"
        "TikTok 2:\n"
        "Логин TikTok 2:\n"
        "Пароль TikTok 2:\n\n"
        "VK 1: https://vk.ru/name1\n"
        "Логин VK 1: login\n"
        "Пароль VK 1: ссылка или пароль\n"
        "VK 2:\n"
        "Логин VK 2:\n"
        "Пароль VK 2:\n\n"
        "Комментарий: что важно знать"
        "</code>\n\n"
        "Пустые строки можно оставить пустыми. Ссылки <code>vk.ru</code> бот сам сохранит как <code>vk.com</code>."
    )


def _parse_quick_creator(text: str) -> tuple[dict[str, str], list[str]]:
    field_map = _quick_field_map()
    data: dict[str, str] = {}
    free_lines: list[str] = []
    current_key = ""

    for raw_line in text.replace("\r\n", "\n").split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        if ":" in line:
            label, value = line.split(":", 1)
            key = _normalize_quick_label(label)
            mapped = field_map.get(key)
            if mapped:
                data[mapped] = value.strip()
                current_key = mapped
                continue
        if current_key and data.get(current_key):
            data[current_key] = f"{data[current_key]}\n{line}".strip()
        else:
            free_lines.append(line)

    if free_lines and not any(data.get(key) for key in ("last_name", "first_name", "phone")):
        _parse_free_name_phone(free_lines, data)

    for key in list(data):
        data[key] = data[key].strip()

    errors = []
    if not data.get("last_name"):
        errors.append("Фамилия")
    if not data.get("first_name"):
        errors.append("Имя")
    if not data.get("phone"):
        errors.append("Телефон")
    return data, errors


def _quick_field_map() -> dict[str, str]:
    aliases = {
        "фамилия": "last_name",
        "имя": "first_name",
        "отчество": "middle_name",
        "телефон": "phone",
        "номер": "phone",
        "номер телефона": "phone",
        "telegram": "telegram_username",
        "телеграм": "telegram_username",
        "tg": "telegram_username",
        "telegram id": "telegram_id",
        "тип": "creator_type",
        "тип блогера": "creator_type",
        "ии": "creator_type",
        "ai": "creator_type",
        "creator type": "creator_type",
        "creator_type": "creator_type",
        "комментарий": "comment",
        "коммент": "comment",
        "instagram 1": "instagram_profile",
        "inst 1": "instagram_profile",
        "инстаграм 1": "instagram_profile",
        "инста 1": "instagram_profile",
        "логин instagram 1": "instagram_login",
        "логин инстаграм 1": "instagram_login",
        "логин инста 1": "instagram_login",
        "пароль instagram 1": "instagram_password_ref",
        "пароль инстаграм 1": "instagram_password_ref",
        "пароль инста 1": "instagram_password_ref",
        "instagram 2": "instagram_profile_2",
        "inst 2": "instagram_profile_2",
        "инстаграм 2": "instagram_profile_2",
        "инста 2": "instagram_profile_2",
        "логин instagram 2": "instagram_login_2",
        "логин инстаграм 2": "instagram_login_2",
        "логин инста 2": "instagram_login_2",
        "пароль instagram 2": "instagram_password_ref_2",
        "пароль инстаграм 2": "instagram_password_ref_2",
        "пароль инста 2": "instagram_password_ref_2",
        "tiktok 1": "tiktok_profile",
        "tik tok 1": "tiktok_profile",
        "тикток 1": "tiktok_profile",
        "тт 1": "tiktok_profile",
        "логин tiktok 1": "tiktok_login",
        "логин тикток 1": "tiktok_login",
        "логин тт 1": "tiktok_login",
        "пароль tiktok 1": "tiktok_password_ref",
        "пароль тикток 1": "tiktok_password_ref",
        "пароль тт 1": "tiktok_password_ref",
        "tiktok 2": "tiktok_profile_2",
        "tik tok 2": "tiktok_profile_2",
        "тикток 2": "tiktok_profile_2",
        "тт 2": "tiktok_profile_2",
        "логин tiktok 2": "tiktok_login_2",
        "логин тикток 2": "tiktok_login_2",
        "логин тт 2": "tiktok_login_2",
        "пароль tiktok 2": "tiktok_password_ref_2",
        "пароль тикток 2": "tiktok_password_ref_2",
        "пароль тт 2": "tiktok_password_ref_2",
        "vk 1": "vk_profile",
        "вк 1": "vk_profile",
        "логин vk 1": "vk_login",
        "логин вк 1": "vk_login",
        "пароль vk 1": "vk_password_ref",
        "пароль вк 1": "vk_password_ref",
        "vk 2": "vk_profile_2",
        "вк 2": "vk_profile_2",
        "логин vk 2": "vk_login_2",
        "логин вк 2": "vk_login_2",
        "пароль vk 2": "vk_password_ref_2",
        "пароль вк 2": "vk_password_ref_2",
    }
    return {_normalize_quick_label(key): value for key, value in aliases.items()}


def _normalize_quick_label(value: str) -> str:
    text = value.strip().lower().replace("ё", "е")
    text = re.sub(r"[\s_#-]+", " ", text)
    return text.strip()


def _parse_free_name_phone(lines: list[str], data: dict[str, str]) -> None:
    text = "\n".join(lines)
    phone_match = re.search(r"(\+?\d[\d\s()/-]{8,}\d)", text)
    if phone_match:
        data["phone"] = phone_match.group(1).strip()
    words = [word for word in re.split(r"\s+", lines[0].strip()) if word]
    if len(words) >= 1:
        data["last_name"] = words[0]
    if len(words) >= 2:
        data["first_name"] = words[1]
    if len(words) >= 3:
        data["middle_name"] = words[2]


def _schedule_background_sync(context: ContextTypes.DEFAULT_TYPE, chat_id: int | str | None, reason: str) -> bool:
    if not chat_id:
        return False
    task = context.application.bot_data.get("manual_sync_task")
    if task and not task.done():
        return False
    context.application.bot_data["manual_sync_task"] = context.application.create_task(
        _background_sync(context, chat_id, reason)
    )
    return True


def _schedule_background_report(context: ContextTypes.DEFAULT_TYPE, chat_id: int | str | None, reason: str) -> bool:
    if not chat_id:
        return False
    sync_task = context.application.bot_data.get("manual_sync_task")
    if sync_task and not sync_task.done():
        return False
    report_task = context.application.bot_data.get("report_task")
    if report_task and not report_task.done():
        return False
    context.application.bot_data["report_task"] = context.application.create_task(
        _background_report(context, chat_id, reason)
    )
    return True


async def _background_sync(context: ContextTypes.DEFAULT_TYPE, chat_id: int | str, reason: str) -> None:
    try:
        result = await _rebuild_posts(context.application)
        await context.bot.send_message(
            chat_id=chat_id,
            text=f"Автообновление отчета ({reason}) готово.\n\n{_sync_result_text(result)}",
            parse_mode=ParseMode.HTML,
        )
    except Exception as exc:
        logger.exception("Background sync failed")
        await context.bot.send_message(chat_id=chat_id, text=f"Автообновление отчета не получилось: {exc}")


async def _background_report(context: ContextTypes.DEFAULT_TYPE, chat_id: int | str, reason: str) -> None:
    try:
        await _rebuild_report(context.application)
        logger.info("Background report rebuild complete: %s", reason)
    except Exception as exc:
        logger.exception("Background report rebuild failed")
        await context.bot.send_message(chat_id=chat_id, text=f"Отчет в таблице не обновился: {exc}")


async def _rebuild_posts(application: Application) -> dict[str, object]:
    store: SheetsStore = application.bot_data["store"]
    lock: asyncio.Lock = application.bot_data.setdefault("sync_lock", asyncio.Lock())
    async with lock:
        result = await asyncio.to_thread(store.rebuild_post_links)
    _invalidate_dashboard_cache(application)
    return result


async def _rebuild_report(application: Application) -> None:
    store: SheetsStore = application.bot_data["store"]
    lock: asyncio.Lock = application.bot_data.setdefault("sync_lock", asyncio.Lock())
    async with lock:
        await asyncio.to_thread(store.rebuild_report)
    _invalidate_dashboard_cache(application)


def _field_alias(field: str) -> str:
    aliases = {
        "фамилия": "last_name",
        "last": "last_name",
        "last_name": "last_name",
        "имя": "first_name",
        "first": "first_name",
        "first_name": "first_name",
        "отчество": "middle_name",
        "middle": "middle_name",
        "middle_name": "middle_name",
        "телефон": "phone",
        "phone": "phone",
        "tg": "telegram_username",
        "telegram": "telegram_username",
        "telegram_username": "telegram_username",
        "telegram_id": "telegram_id",
        "тип": "creator_type",
        "тип блогера": "creator_type",
        "тип_блогера": "creator_type",
        "тип-блогера": "creator_type",
        "creator_type": "creator_type",
        "creator": "creator_type",
        "ai": "creator_type",
        "ии": "creator_type",
        "коммент": "comment",
        "комментарий": "comment",
        "comment": "comment",
    }
    return aliases.get(field.strip().lower(), field.strip())


async def _answer_callback(query, text: str | None = None, show_alert: bool = False) -> None:
    with suppress(TelegramError):
        if text is None:
            await query.answer()
        else:
            await query.answer(text, show_alert=show_alert)


async def _require_access(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if await _has_access(update, context):
        return True
    if update.effective_message:
        await update.effective_message.reply_text(
            "Доступ закрыт. Нажмите /manager или /менеджер, чтобы отправить заявку на роль менеджера.",
            reply_markup=ReplyKeyboardRemove(),
        )
    return False


async def _require_owner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if await _is_owner(update, context):
        return True
    if update.effective_message:
        await update.effective_message.reply_text("Эта команда доступна только главному админу.")
    return False


async def _has_access(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    user = update.effective_user
    if not user:
        return False
    config: BotConfig = context.application.bot_data["config"]
    if user.id in config.admin_telegram_ids or _same_username(user.username, config.owner_telegram_username):
        return True

    store: SheetsStore = context.application.bot_data["store"]
    return await _cached_store_check(
        context.application,
        ("access", user.id),
        lambda: store.is_user_approved(user.id, user.username),
    )


async def _is_owner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    user = update.effective_user
    if not user:
        return False
    config: BotConfig = context.application.bot_data["config"]
    chat = update.effective_chat
    chat_id = chat.id if chat else None
    chat_username = chat.username if chat else None
    if user.id in config.admin_telegram_ids or _same_username(user.username, config.owner_telegram_username):
        return True
    if _same_owner_chat(config, chat_id, chat_username):
        return True

    store: SheetsStore = context.application.bot_data["store"]
    return await _cached_store_check(
        context.application,
        ("owner", user.id, chat_id or ""),
        lambda: store.is_user_owner(user.id, user.username, chat_id, chat_username),
    )


async def _cached_store_check(application: Application, key: tuple[object, ...], checker) -> bool:
    cache: dict[tuple[object, ...], dict[str, object]] = application.bot_data.setdefault("access_cache", {})
    now = time.monotonic()
    cached = cache.get(key)
    if cached and now < float(cached.get("expires_at", 0)):
        return bool(cached.get("value"))

    value = bool(await asyncio.to_thread(checker))
    ttl = ACCESS_CACHE_TTL_SECONDS if value else ACCESS_DENIED_CACHE_TTL_SECONDS
    cache[key] = {"value": value, "expires_at": now + ttl}
    return value


def _drop_access_cache(application: Application, telegram_id: int) -> None:
    cache: dict[tuple[object, ...], dict[str, object]] = application.bot_data.setdefault("access_cache", {})
    for key in list(cache):
        if len(key) > 1 and key[1] == telegram_id:
            cache.pop(key, None)


def _clean_username(value: str | None) -> str:
    return str(value or "").strip().lstrip("@").lower()


def _same_username(left: str | None, right: str | None) -> bool:
    left_clean = _clean_username(left)
    right_clean = _clean_username(right)
    return bool(left_clean and right_clean and left_clean == right_clean)


def _same_owner_chat(config: BotConfig, chat_id: int | None, chat_username: str | None) -> bool:
    notify_chat = str(config.owner_notify_chat_id or "").strip()
    if notify_chat and chat_id is not None and notify_chat == str(chat_id):
        return True
    return _same_username(chat_username, config.owner_telegram_username) or _same_username(chat_username, notify_chat)


def _actor(update: Update) -> str:
    user = update.effective_user
    if not user:
        return "unknown"
    username = f"@{user.username}" if user.username else "no_username"
    return f"{user.full_name} ({username}, {user.id})"

import asyncio
import calendar
import os
from datetime import datetime

import gspread
import requests
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from google.oauth2.service_account import Credentials


BOT_TOKEN = "8704558739:AAGtkXzHzBk7-jds0e4wsIzQA7YMwXSV_-s"
SPREADSHEET_NAME = "ПРОВЕРКА БОТА"

STATUS_COLUMN = "AO"

user_state = {}

STATUSES = [
    "Не готово",
    "Раб",
    "Готово",
    "Готово (ранее раб)",
    "Раб (повторно)",
    "Не предъявлялось",
]

MONTHS = {
    1: "Январь",
    2: "Февраль",
    3: "Март",
    4: "Апрель",
    5: "Май",
    6: "Июнь",
    7: "Июль",
    8: "Август",
    9: "Сентябрь",
    10: "Октябрь",
    11: "Ноябрь",
    12: "Декабрь",
}

scopes = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

creds = Credentials.from_service_account_file(
    "credentials.json",
    scopes=scopes
)

client = gspread.authorize(creds)
spreadsheet = client.open(SPREADSHEET_NAME)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


def main_menu_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📅 Выбрать дату", callback_data="choose_date")],
            [InlineKeyboardButton(text="📄 Выгрузить PDF", callback_data="export_pdf")],
        ]
    )


def months_keyboard():
    buttons = []
    row = []

    for month_number, month_name in MONTHS.items():
        row.append(
            InlineKeyboardButton(
                text=month_name,
                callback_data=f"month:{month_number}"
            )
        )

        if len(row) == 3:
            buttons.append(row)
            row = []

    if row:
        buttons.append(row)

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def days_keyboard(month):
    year = datetime.now().year
    days_count = calendar.monthrange(year, month)[1]

    buttons = []
    row = []

    for day in range(1, days_count + 1):
        row.append(
            InlineKeyboardButton(
                text=str(day),
                callback_data=f"day:{day}"
            )
        )

        if len(row) == 7:
            buttons.append(row)
            row = []

    if row:
        buttons.append(row)

    buttons.append([
        InlineKeyboardButton(text="⬅️ Назад к месяцам", callback_data="choose_date")
    ])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def make_keyboard(items, prefix, page=0, page_size=15):
    buttons = []

    start = page * page_size
    end = start + page_size

    for i, item in enumerate(items[start:end], start=start):
        buttons.append([
            InlineKeyboardButton(
                text=item[:50],
                callback_data=f"{prefix}:{i}"
            )
        ])

    nav_buttons = []

    if page > 0:
        nav_buttons.append(
            InlineKeyboardButton(
                text="⬅️ Назад",
                callback_data=f"{prefix}_page:{page - 1}"
            )
        )

    if end < len(items):
        nav_buttons.append(
            InlineKeyboardButton(
                text="➡️ Дальше",
                callback_data=f"{prefix}_page:{page + 1}"
            )
        )

    if nav_buttons:
        buttons.append(nav_buttons)

    buttons.append([
        InlineKeyboardButton(text="📅 Изменить дату", callback_data="choose_date"),
        InlineKeyboardButton(text="📄 PDF", callback_data="export_pdf"),
    ])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def after_status_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Да, заполнить другую систему", callback_data="same_object")],
            [InlineKeyboardButton(text="🏠 Выбрать другой адрес", callback_data="choose_another_object")],
            [InlineKeyboardButton(text="📄 Выгрузить PDF", callback_data="export_pdf")],
            [InlineKeyboardButton(text="📅 Изменить дату", callback_data="choose_date")],
        ]
    )


def get_objects(ws):
    values = ws.get_all_values()
    objects = []

    for row_index, row in enumerate(values, start=1):
        g_value = row[6].strip() if len(row) > 6 else ""
        h_value = row[7].strip() if len(row) > 7 else ""

        if not g_value or not h_value:
            continue

        if g_value.replace(".", "").isdigit():
            objects.append({
                "title": f"{g_value} {h_value}",
                "row": row_index
            })

    return objects


def get_systems(ws, start_row, end_row):
    values = ws.get_all_values()
    systems = []

    end_row = min(end_row, len(values))

    for row_index in range(start_row, end_row + 1):
        row = values[row_index - 1]

        a_value = row[0].strip() if len(row) > 0 else ""
        c_value = row[2].strip() if len(row) > 2 else ""
        current_status = row[40].strip() if len(row) > 40 else ""

        if not a_value or not c_value:
            continue

        if a_value.isdigit():
            title = f"{a_value}. {c_value}"

            if current_status:
                title += f" — сейчас: {current_status}"

            systems.append({
                "title": title,
                "row": row_index
            })

    return systems


async def show_objects(message_or_callback, user_id):
    state = user_state[user_id]
    ws = spreadsheet.worksheet(state["worksheet"])

    objects = get_objects(ws)

    if not objects:
        await message_or_callback.answer("Объекты не найдены")
        return

    state["objects"] = objects
    state["step"] = "object"

    keyboard = make_keyboard(
        [obj["title"] for obj in objects],
        "object",
        page=0
    )

    await message_or_callback.answer(
        f"Текущий лист: {state['worksheet']}\n\n"
        f"Найдено объектов: {len(objects)}\n\n"
        f"Выберите объект:",
        reply_markup=keyboard
    )


async def show_systems(message_or_callback, user_id):
    state = user_state[user_id]
    ws = spreadsheet.worksheet(state["worksheet"])

    objects = state["objects"]
    selected_object = state["selected_object"]
    index = state["selected_object_index"]

    current_row = selected_object["row"]

    if index + 1 < len(objects):
        next_row = objects[index + 1]["row"] - 1
    else:
        next_row = current_row + 50

    systems = get_systems(ws, current_row, next_row)

    if not systems:
        await message_or_callback.answer("Системы не найдены")
        return

    state["systems"] = systems
    state["step"] = "system"

    keyboard = make_keyboard(
        [s["title"] for s in systems],
        "system",
        page=0
    )

    await message_or_callback.answer(
        f"Объект:\n{selected_object['title']}\n\n"
        f"Найдено систем: {len(systems)}\n\n"
        f"Выберите систему:",
        reply_markup=keyboard
    )


def export_current_sheet_to_pdf(user_id):
    state = user_state[user_id]

    if "worksheet" not in state:
        return None, "Сначала выберите дату."

    ws = spreadsheet.worksheet(state["worksheet"])

    spreadsheet_id = spreadsheet.id
    gid = ws.id

    url = (
        f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export"
        f"?format=pdf"
        f"&gid={gid}"
        f"&portrait=true"
        f"&size=A4"
        f"&fitw=true"
        f"&sheetnames=false"
        f"&printtitle=false"
        f"&pagenumbers=false"
        f"&gridlines=false"
        f"&fzr=false"
    )

    headers = {
        "Authorization": f"Bearer {creds.token}"
    }

    creds.refresh(requests.Request()) if False else None

    auth_req = requests.Request()

    from google.auth.transport.requests import Request
    creds.refresh(Request())

    headers = {
        "Authorization": f"Bearer {creds.token}"
    }

    response = requests.get(url, headers=headers)

    if response.status_code != 200:
        return None, f"Не удалось выгрузить PDF. Код ошибки: {response.status_code}"

    safe_name = state["worksheet"].replace(" ", "_").replace(".", "_")
    file_path = f"{safe_name}.pdf"

    with open(file_path, "wb") as file:
        file.write(response.content)

    return file_path, None


@dp.message(CommandStart())
async def start(message: types.Message):
    user_id = message.from_user.id

    if user_id not in user_state:
        user_state[user_id] = {}

    await message.answer(
        "Выберите действие:",
        reply_markup=main_menu_keyboard()
    )


@dp.callback_query(F.data == "choose_date")
async def choose_date_handler(callback: types.CallbackQuery):
    user_id = callback.from_user.id

    if user_id not in user_state:
        user_state[user_id] = {}

    user_state[user_id]["step"] = "month"

    await callback.message.answer(
        "Выберите месяц:",
        reply_markup=months_keyboard()
    )

    await callback.answer()


@dp.callback_query(F.data.startswith("month:"))
async def month_handler(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    month = int(callback.data.split(":")[1])

    user_state[user_id]["selected_month"] = month
    user_state[user_id]["step"] = "day"

    await callback.message.answer(
        f"Месяц: {MONTHS[month]}\nВыберите день:",
        reply_markup=days_keyboard(month)
    )

    await callback.answer()


@dp.callback_query(F.data.startswith("day:"))
async def day_handler(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    state = user_state[user_id]

    day = int(callback.data.split(":")[1])
    month = state["selected_month"]

    sheet_name = f"ИТОГ {day:02d}.{month:02d}"

    try:
        spreadsheet.worksheet(sheet_name)
    except gspread.WorksheetNotFound:
        await callback.message.answer(
            f"Лист не найден: {sheet_name}\n\n"
            f"Выберите другую дату."
        )
        await callback.answer()
        return

    state["worksheet"] = sheet_name

    await callback.message.answer(
        f"Дата выбрана ✅\n"
        f"Лист: {sheet_name}"
    )

    await show_objects(callback.message, user_id)

    await callback.answer()


@dp.callback_query(F.data == "export_pdf")
async def export_pdf_handler(callback: types.CallbackQuery):
    user_id = callback.from_user.id

    if user_id not in user_state:
        user_state[user_id] = {}

    await callback.message.answer("Готовлю PDF...")

    file_path, error = export_current_sheet_to_pdf(user_id)

    if error:
        await callback.message.answer(error)
        await callback.answer()
        return

    await callback.message.answer_document(
        FSInputFile(file_path),
        caption=f"PDF: {user_state[user_id]['worksheet']}"
    )

    try:
        os.remove(file_path)
    except OSError:
        pass

    await callback.answer()


@dp.callback_query(F.data.startswith("object_page:"))
async def object_page_handler(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    state = user_state[user_id]

    page = int(callback.data.split(":")[1])

    keyboard = make_keyboard(
        [obj["title"] for obj in state["objects"]],
        "object",
        page=page
    )

    await callback.message.edit_text(
        f"Текущий лист: {state['worksheet']}\n\n"
        f"Найдено объектов: {len(state['objects'])}\n\n"
        f"Выберите объект:",
        reply_markup=keyboard
    )

    await callback.answer()


@dp.callback_query(F.data.startswith("object:"))
async def object_handler(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    state = user_state[user_id]

    index = int(callback.data.split(":")[1])

    state["selected_object_index"] = index
    state["selected_object"] = state["objects"][index]

    await show_systems(callback.message, user_id)

    await callback.answer()


@dp.callback_query(F.data.startswith("system_page:"))
async def system_page_handler(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    state = user_state[user_id]

    page = int(callback.data.split(":")[1])

    keyboard = make_keyboard(
        [s["title"] for s in state["systems"]],
        "system",
        page=page
    )

    await callback.message.edit_text(
        f"Объект:\n{state['selected_object']['title']}\n\n"
        f"Найдено систем: {len(state['systems'])}\n\n"
        f"Выберите систему:",
        reply_markup=keyboard
    )

    await callback.answer()


@dp.callback_query(F.data.startswith("system:"))
async def system_handler(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    state = user_state[user_id]

    index = int(callback.data.split(":")[1])

    state["selected_system"] = state["systems"][index]
    state["step"] = "status"

    keyboard = make_keyboard(
        STATUSES,
        "status",
        page=0,
        page_size=10
    )

    await callback.message.answer(
        f"Система:\n{state['selected_system']['title']}\n\n"
        f"Выберите статус:",
        reply_markup=keyboard
    )

    await callback.answer()


@dp.callback_query(F.data.startswith("status:"))
async def status_handler(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    state = user_state[user_id]

    index = int(callback.data.split(":")[1])
    status = STATUSES[index]

    ws = spreadsheet.worksheet(state["worksheet"])
    row = state["selected_system"]["row"]

    ws.update(
        f"{STATUS_COLUMN}{row}",
        [[status]]
    )

    await callback.message.answer(
        f"Статус обновлен ✅\n\n"
        f"Лист: {state['worksheet']}\n"
        f"Объект: {state['selected_object']['title']}\n"
        f"Система: {state['selected_system']['title']}\n"
        f"Ячейка: {STATUS_COLUMN}{row}\n"
        f"Статус: {status}\n\n"
        f"Заполнить еще систему по этому адресу?",
        reply_markup=after_status_keyboard()
    )

    await callback.answer()


@dp.callback_query(F.data == "same_object")
async def same_object_handler(callback: types.CallbackQuery):
    user_id = callback.from_user.id

    await show_systems(callback.message, user_id)

    await callback.answer()


@dp.callback_query(F.data == "choose_another_object")
async def choose_another_object_handler(callback: types.CallbackQuery):
    user_id = callback.from_user.id

    await show_objects(callback.message, user_id)

    await callback.answer()


async def main():
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
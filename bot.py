import logging, asyncio, sqlite3, datetime, os
from aiogram import Bot, Dispatcher, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils import executor
from pytube import YouTube
import yt_dlp
from moviepy.editor import VideoFileClip
from dotenv import load_dotenv

# === CONFIG ===
BOT_TOKEN = "7772820876:AAEGz0yX4iPzL4fxkBBeOmwtk0KmRe966e0"
ADMINS = [5056559064, 5764884543, 8099763592]
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(bot)
logging.basicConfig(level=logging.INFO)

# === DB INIT ===
def init_db():
    conn = sqlite3.connect("users.db")
    c = conn.cursor()
    c.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER, username TEXT, join_date TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS downloads (user_id INTEGER, platform TEXT, timestamp TEXT)")
    conn.commit()
    conn.close()

def log_user(user_id, username):
    conn = sqlite3.connect("users.db")
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO users VALUES (?, ?, ?)", (user_id, username, datetime.datetime.now().isoformat()))
    conn.commit()
    conn.close()

def log_download(user_id, platform):
    conn = sqlite3.connect("users.db")
    c = conn.cursor()
    c.execute("INSERT INTO downloads VALUES (?, ?, ?)", (user_id, platform, datetime.datetime.now().isoformat()))
    conn.commit()
    conn.close()

def get_stats():
    conn = sqlite3.connect("users.db")
    c = conn.cursor()
    total = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    active = c.execute("SELECT COUNT(DISTINCT user_id) FROM downloads WHERE timestamp >= datetime('now', '-7 days')").fetchone()[0]
    downloads = c.execute("SELECT COUNT(*) FROM downloads").fetchone()[0]
    conn.close()
    return {"total": total, "active": active, "downloads": downloads}

def export_csv():
    conn = sqlite3.connect("users.db")
    c = conn.cursor()
    rows = c.execute("SELECT * FROM users").fetchall()
    with open("users.csv", "w") as f:
        f.write("User ID,Username,Join Date\n")
        for r in rows:
            f.write(f"{r[0]},{r[1]},{r[2]}\n")
    return "users.csv"

# === UTILS ===
def is_sleep_time():
    now = datetime.datetime.utcnow().hour + 3  # МСК/Киев
    return 1 <= now < 6

def extract_audio(video_path):
    try:
        clip = VideoFileClip(video_path)
        clip.audio.write_audiofile("audio.mp3")
        return "audio.mp3"
    except:
        return None

async def fetch_youtube(url):
    try:
        yt = YouTube(url)
        stream = yt.streams.filter(progressive=True, file_extension='mp4').order_by('resolution').desc().first()
        path = stream.download(filename="video.mp4")
        return {
            "platform": "youtube",
            "media": [path],
            "text": yt.title,
            "video_url": path
        }
    except:
        return None

async def fetch_other_platforms(url):
    try:
        ydl_opts = {
            'outtmpl': 'video.mp4',
            'quiet': True,
            'no_warnings': True,
            'format': 'mp4',
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            title = info.get("title", "")
            return {
                "platform": "other",
                "media": ["video.mp4"],
                "text": title,
                "video_url": "video.mp4"
            }
    except:
        return None

async def fetch_content(url):
    if "youtube.com" in url or "youtu.be" in url:
        return await fetch_youtube(url)
    else:
        return await fetch_other_platforms(url)

# === BOT ===
@dp.message_handler(commands=["start"])
async def start(msg: types.Message):
    log_user(msg.from_user.id, msg.from_user.username)
    await msg.answer(
        "👋 Добро пожаловать!\n\n"
        "Скинь ссылку на TikTok, Instagram, Pinterest или YouTube — и получи видео без ограничений по качеству.\n\n"
        "📢 Новости: @TokDropX"
    )

@dp.message_handler(lambda m: m.text and "http" in m.text)
async def handle_link(msg: types.Message):
    if is_sleep_time() and msg.from_user.id not in ADMINS:
        return await msg.answer("😴 Время сна (01:00–06:00 МСК). Попробуйте позже.")

    wait_msg = await msg.answer("⏳ Скачиваю видео, подождите…")
    content = await fetch_content(msg.text)
    await bot.delete_message(msg.chat.id, wait_msg.message_id)

    if not content:
        return await msg.answer("⚠️ Не удалось загрузить. Возможно, ссылка недействительна.")

    for media in content.get("media", []):
        if media.endswith(".jpg"):
            await msg.answer_photo(open(media, "rb"), caption="Вот ваше фото 📸\nСпасибо, что пользуетесь нашим ботом — @TokDropXBot")
        else:
            await msg.answer_video(open(media, "rb"), caption="Вот ваше видео 🎬\nСпасибо, что пользуетесь нашим ботом — @TokDropXBot")

    if content.get("text"):
        await msg.answer(content["text"])

    if content.get("video_url"):
        audio_file = extract_audio(content["video_url"])
        if audio_file:
            await msg.answer_audio(open(audio_file, "rb"))

    log_download(msg.from_user.id, content.get("platform"))

@dp.message_handler(commands=["admin"])
async def admin_panel(msg: types.Message):
    if msg.from_user.id not in ADMINS: return
    kb = InlineKeyboardMarkup().add(
        InlineKeyboardButton("📊 Статистика", callback_data="stats"),
        InlineKeyboardButton("✉️ Рассылка", callback_data="broadcast"),
        InlineKeyboardButton("⛔️ Выключить бота", callback_data="disable"),
        InlineKeyboardButton("✅ Включить бота", callback_data="enable")
    )
    await msg.answer("Админ-панель:", reply_markup=kb)

@dp.callback_query_handler(lambda c: c.data in ["stats", "broadcast", "disable", "enable"])
async def admin_actions(call: types.CallbackQuery):
    if call.from_user.id not in ADMINS: return

    if call.data == "stats":
        stats = get_stats()
        csv_path = export_csv()
        await call.message.answer(f"📊 Всего пользователей: {stats['total']}\nАктивных за 7 дней: {stats['active']}\nСкачиваний: {stats['downloads']}")
        await call.message.answer_document(open(csv_path, "rb"))

    elif call.data == "broadcast":
        await call.message.answer("✏️ Введите текст рассылки:")
        # FSM можно добавить позже

    elif call.data == "disable":
        await call.message.answer("⛔️ Бот выключен")
        # broadcast всем: "⛔️ Бот временно не работает"

    elif call.data == "enable":
        await call.message.answer("✅ Бот снова работает")
        # broadcast всем: "✅ Бот снова работает"

if __name__ == "__main__":
    init_db()
    executor.start_polling(dp)

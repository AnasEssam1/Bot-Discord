# -*- coding: utf-8 -*-
import time
import sqlite3
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo  # على ويندوز: pip install tzdata
import discord
from discord.ext import commands

# ================== إعداداتك المباشرة ==================
TOKEN = "Add your Bot TOKEN here"   # <<< بدّلها بتوكن البوت
#TARGET_VOICE_CHANNEL_IDS_developers_room = [add first voice room here that bot monitor it]   # IDs الرومات الصوتية اللي هتتتبعها
#TARGET_VOICE_CHANNEL_IDS_brainstorming_room = [add second voice room here that bot monitor it]
#LOG_TEXT_CHANNEL_ID = add channel that your reports sent to it          # ID روم اللوج النصية
TIMEZONE = "Africa/Cairo"                          # غيّرها لو عايز
# ======================================================

TZ = ZoneInfo(TIMEZONE)
DB_PATH = "worktime.db"

# -------- Intents --------
intents = discord.Intents.default()
intents.members = True
intents.voice_states = True
intents.message_content = True  # لازم True علشان أوامر البوت التقليدية

bot = commands.Bot(command_prefix="/", intents=intents)

# ================= أدوات وقت/تنسيق =================
def now_ts() -> int:
    return int(time.time())

def dt_from_ts(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, TZ)

def start_of_today(ts_ref: int | None = None) -> int:
    dt = dt_from_ts(ts_ref or now_ts())
    sod = datetime(dt.year, dt.month, dt.day, tzinfo=TZ)
    return int(sod.timestamp())

def start_of_week(ts_ref: int | None = None) -> int:
    dt = dt_from_ts(ts_ref or now_ts())
    monday = dt - timedelta(days=dt.weekday())  # Mon=0..Sun=6
    sow = datetime(monday.year, monday.month, monday.day, tzinfo=TZ)
    return int(sow.timestamp())

def humanize(seconds: int) -> str:
    seconds = int(seconds)
    h, r = divmod(seconds, 3600)
    m, s = divmod(r, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"

def pretty(dt: datetime) -> str:
    return dt.strftime("%a %I:%M %p").lstrip("0")

def is_in_targets(channel: discord.abc.GuildChannel | None) -> bool:
    # ✅ يرجّع True لو القناة ضمن أي واحدة من القائمتين
    if not channel:
        return False
    return (
       # channel.id in TARGET_VOICE_CHANNEL_IDS_developers_room
       # or channel.id in TARGET_VOICE_CHANNEL_IDS_brainstorming_room
    )

# ================= قاعدة البيانات =================
def init_db():
    with sqlite3.connect(DB_PATH) as con:
        cur = con.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS active_sessions (
                user_id INTEGER PRIMARY KEY,
                start_ts INTEGER NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                user_id INTEGER NOT NULL,
                start_ts INTEGER NOT NULL,
                end_ts INTEGER NOT NULL,
                duration_seconds INTEGER NOT NULL,
                PRIMARY KEY (user_id, start_ts)
            )
        """)
        for alter in (
            "ALTER TABLE sessions ADD COLUMN username TEXT",
            "ALTER TABLE sessions ADD COLUMN guild_id INTEGER",
            "ALTER TABLE sessions ADD COLUMN channel_id INTEGER",
        ):
            try:
                cur.execute(alter)
            except sqlite3.OperationalError:
                pass
        con.commit()

def get_active_start(user_id: int) -> int | None:
    with sqlite3.connect(DB_PATH) as con:
        cur = con.cursor()
        cur.execute("SELECT start_ts FROM active_sessions WHERE user_id=?", (user_id,))
        row = cur.fetchone()
        return row[0] if row else None

def add_active_session(user_id: int, start_ts: int) -> None:
    with sqlite3.connect(DB_PATH) as con:
        cur = con.cursor()
        cur.execute(
            "INSERT OR REPLACE INTO active_sessions (user_id, start_ts) VALUES (?, ?)",
            (user_id, start_ts),
        )
        con.commit()

def remove_active_session(user_id: int) -> int | None:
    with sqlite3.connect(DB_PATH) as con:
        cur = con.cursor()
        cur.execute("SELECT start_ts FROM active_sessions WHERE user_id=?", (user_id,))
        row = cur.fetchone()
        cur.execute("DELETE FROM active_sessions WHERE user_id=?", (user_id,))
        con.commit()
        return row[0] if row else None

def save_session(
    user_id: int,
    start_ts: int,
    end_ts: int,
    username: str | None = None,
    guild_id: int | None = None,
    channel_id: int | None = None,
) -> int:
    duration = max(0, end_ts - start_ts)
    with sqlite3.connect(DB_PATH) as con:
        cur = con.cursor()
        cur.execute(
            """
            INSERT OR REPLACE INTO sessions
            (user_id, start_ts, end_ts, duration_seconds, username, guild_id, channel_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, start_ts, end_ts, duration, username, guild_id, channel_id),
        )
        con.commit()
    return duration

def sum_durations(user_id: int, since_ts: int | None = None) -> int:
    with sqlite3.connect(DB_PATH) as con:
        cur = con.cursor()
        if since_ts is None:
            cur.execute("SELECT COALESCE(SUM(duration_seconds),0) FROM sessions WHERE user_id=?", (user_id,))
        else:
            cur.execute(
                "SELECT COALESCE(SUM(duration_seconds),0) FROM sessions WHERE user_id=? AND end_ts>=?",
                (user_id, since_ts),
            )
        row = cur.fetchone()
        return int(row[0] or 0)

def sum_today(user_id: int) -> int:
    return sum_durations(user_id, start_of_today())

def sum_this_week(user_id: int) -> int:
    return sum_durations(user_id, start_of_week())

def count_today_sessions(user_id: int) -> int:
    sod = start_of_today()
    with sqlite3.connect(DB_PATH) as con:
        cur = con.cursor()
        cur.execute("SELECT COUNT(*) FROM sessions WHERE user_id=? AND end_ts>=?", (user_id, sod))
        row = cur.fetchone()
        return int(row[0] or 0)

def count_all_sessions(user_id: int) -> int:
    with sqlite3.connect(DB_PATH) as con:
        cur = con.cursor()
        cur.execute("SELECT COUNT(*) FROM sessions WHERE user_id=?", (user_id,))
        row = cur.fetchone()
        return int(row[0] or 0)

def reset_db():
    with sqlite3.connect(DB_PATH) as con:
        cur = con.cursor()
        cur.execute("DELETE FROM active_sessions")
        cur.execute("DELETE FROM sessions")
        con.commit()

def hours_decimal(seconds: int) -> str:
    return f"{(max(0, int(seconds)) / 3600):.2f} h"

# ================= أحداث الديسكورد =================
@bot.event
async def on_ready():
    init_db()
    print(f"✅ Logged in as {bot.user} (ID: {bot.user.id})")

   # for vc_id in TARGET_VOICE_CHANNEL_IDS_developers_room + TARGET_VOICE_CHANNEL_IDS_brainstorming_room:
   #     ch = bot.get_channel(vc_id) or await bot.fetch_channel(vc_id)
   #     if isinstance(ch, discord.VoiceChannel):
   #         for member in ch.members:
    #            if member.bot:
     #               continue
      #          if get_active_start(member.id) is None:
       #             add_active_session(member.id, now_ts())

    #log_ch = bot.get_channel(LOG_TEXT_CHANNEL_ID) or await bot.fetch_channel(LOG_TEXT_CHANNEL_ID)
    #if not isinstance(log_ch, (discord.TextChannel, discord.Thread)):
     #   print(f"⚠️ LOG_TEXT_CHANNEL_ID ({LOG_TEXT_CHANNEL_ID}) مش قناة نصية. النوع: {type(log_ch)}")
    #print("🎯 Tracking voice channels:", TARGET_VOICE_CHANNEL_IDS_developers_room)
    #print("🎯 Tracking voice channels:", TARGET_VOICE_CHANNEL_IDS_brainstorming_room)

@bot.event
async def on_voice_state_update(member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
    if member.bot:
        return

    try:
        joined_target = is_in_targets(after.channel) and not is_in_targets(before.channel)
        left_target   = is_in_targets(before.channel) and not is_in_targets(after.channel)

        # ---------------- دخول روم متتبعة ----------------
        if joined_target:
            add_active_session(member.id, now_ts())

            # Embed دخول
           # ch = bot.get_channel(LOG_TEXT_CHANNEL_ID) or await bot.fetch_channel(LOG_TEXT_CHANNEL_ID)
            if isinstance(ch, (discord.TextChannel, discord.Thread)):
                embed = discord.Embed(
                    title="🚀 دخول روم صوتية",
                    color=discord.Color.green(),
                    timestamp=datetime.now(TZ)
                )
                try:
                    icon_url = member.display_avatar.url
                except Exception:
                    icon_url = None
                embed.set_author(name=str(member), icon_url=icon_url)
                embed.add_field(name="المستخدم", value=f"{member.display_name}\n`ID: {member.id}`", inline=False)
                embed.add_field(name="الروم", value=after.channel.name if after and after.channel else "❓", inline=True)
                embed.set_footer(text=f"Channel ID: {after.channel.id if after and after.channel else 'N/A'}")
                await ch.send(embed=embed)

        # ---------------- خروج من روم متتبعة ----------------
        if left_target:
            started = remove_active_session(member.id)
            if started is None:
                return

            ended = now_ts()
            duration = save_session(
                user_id=member.id,
                start_ts=started,
                end_ts=ended,
                username=member.display_name,
                guild_id=member.guild.id if member.guild else None,
                channel_id=before.channel.id if before and before.channel else None
            )

            total_today = sum_today(member.id)
            total_week  = sum_this_week(member.id)
            total_all   = sum_durations(member.id, None)
            sessions_today = count_today_sessions(member.id)

            # Embed خروج + مدة الجلسة بالساعات
            ch = bot.get_channel(LOG_TEXT_CHANNEL_ID) or await bot.fetch_channel(LOG_TEXT_CHANNEL_ID)
            if isinstance(ch, (discord.TextChannel, discord.Thread)):
                embed = discord.Embed(
                    title="🚪 خروج من روم صوتية",
                    color=discord.Color.red(),
                    timestamp=datetime.now(TZ)
                )
                try:
                    icon_url = member.display_avatar.url
                except Exception:
                    icon_url = None
                embed.set_author(name=str(member), icon_url=icon_url)
                embed.add_field(name="المستخدم", value=f"{member.display_name}\n`ID: {member.id}`", inline=False)
                embed.add_field(
                    name="الروم",
                    value=before.channel.name if before and before.channel else "❓",
                    inline=True
                )
                embed.add_field(
                    name="In → Out",
                    value=f"{pretty(dt_from_ts(started))} → {pretty(dt_from_ts(ended))}",
                    inline=False
                )
                embed.add_field(name="مدة الجلسة", value=f"{humanize(duration)} ({hours_decimal(duration)})", inline=True)
                embed.add_field(name="جلسات اليوم", value=str(sessions_today), inline=True)
                embed.add_field(name="إجمالي اليوم", value=humanize(total_today), inline=True)
                embed.add_field(name="إجمالي الأسبوع", value=humanize(total_week), inline=True)
                embed.add_field(name="الإجمالي الكلي", value=humanize(total_all), inline=True)

            #    all_targets = TARGET_VOICE_CHANNEL_IDS_developers_room + TARGET_VOICE_CHANNEL_IDS_brainstorming_room
                embed.set_footer(text=f"الرومات المتتبعة: {', '.join(map(str, all_targets))}")
                await ch.send(embed=embed)
            else:
                print(f"⚠️ قناة اللوج مش نصية: {type(ch)}")

    except Exception as e:
        print(f"⚠️ Ignored exception in on_voice_state_update: {e}")


# ----- /mystats -----
@bot.command(name="mystats", help="اعرض إحصائياتك (اليوم/الأسبوع/الإجمالي).")
async def mystats(ctx: commands.Context):
    user = ctx.author
    total_today = sum_today(user.id)
    total_week  = sum_this_week(user.id)
    total_all   = sum_durations(user.id, None)

    embed = discord.Embed(title="إحصائياتك", color=discord.Color.green(), timestamp=datetime.now(TZ))
    try:
        avatar = user.display_avatar.url
    except Exception:
        avatar = None
    embed.set_author(name=str(user), icon_url=avatar)
    embed.add_field(name="اليوم", value=humanize(total_today), inline=True)
    embed.add_field(name="الأسبوع", value=humanize(total_week), inline=True)
    embed.add_field(name="الإجمالي", value=humanize(total_all), inline=True)
    await ctx.reply(embed=embed)

# ----- /mysessions -----
@bot.command(name="mysessions", help="اعرض آخر جلساتك (in/out/المدة).")
async def mysessions(ctx: commands.Context, limit: int = 10):
    user = ctx.author
    with sqlite3.connect(DB_PATH) as con:
        cur = con.cursor()
        cur.execute("""
            SELECT start_ts, end_ts, duration_seconds
            FROM sessions
            WHERE user_id=?
            ORDER BY end_ts DESC
            LIMIT ?
        """, (user.id, max(1, min(limit, 50))))
        rows = cur.fetchall()

    if not rows:
        return await ctx.reply("مافيش جلسات محفوظة لسه 🤷‍♂️")

    lines = []
    for start_ts, end_ts, dur in rows:
        start_dt = dt_from_ts(start_ts)
        end_dt   = dt_from_ts(end_ts)
        lines.append(f"in {pretty(start_dt)}  -  out {pretty(end_dt)}  |  {humanize(dur)}")

    total_sessions = count_all_sessions(user.id)
    total_today = sum_today(user.id)
    total_week  = sum_this_week(user.id)
    total_all   = sum_durations(user.id, None)

    embed = discord.Embed(
        title="آخر جلساتك",
        color=discord.Color.orange(),
        timestamp=datetime.now(TZ)
    )
    try:
        avatar = user.display_avatar.url
    except Exception:
        avatar = None
    embed.set_author(name=str(user), icon_url=avatar)
    embed.add_field(
        name=f"Sessions (آخر {len(lines)})",
        value="```\n" + "\n".join(lines) + "\n```",
        inline=False
    )
    embed.add_field(name="عدد الجلسات الكلي", value=str(total_sessions), inline=True)
    embed.add_field(name="إجمالي اليوم", value=humanize(total_today), inline=True)
    embed.add_field(name="إجمالي الأسبوع", value=humanize(total_week), inline=True)
    embed.add_field(name="الإجمالي الكلي", value=humanize(total_all), inline=True)

    await ctx.reply(embed=embed)

# ----- /resetdb -----
@bot.command(name="resetdb", help="🛑 مالك فقط: تصفير الداتابيز بالكامل.")
@commands.is_owner()
async def resetdb_cmd(ctx: commands.Context):
    reset_db()
    await ctx.reply("✅ تم تصفير الداتابيز بالكامل.")

# ----- تشغيل البوت -----
if __name__ == "__main__":
    if not TOKEN or TOKEN == "حط_التوكن_بتاعك_هنا":
        raise SystemExit("❌ عدّل TOKEN فوق قبل التشغيل.")
    bot.run(TOKEN)

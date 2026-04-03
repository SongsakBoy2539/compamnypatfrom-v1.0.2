import os
from dotenv import load_dotenv
import telebot
import requests
import json
from telebot import types
from datetime import datetime
from math import sin, cos, sqrt, atan2, radians
from apscheduler.schedulers.background import BackgroundScheduler
from database import (
    get_connection, save_break, get_latest_open_break, 
    is_employee_registered, get_employee_name, get_start_time, 
    calculate_minutes, get_setting, set_setting,
    get_current_breaking_count, get_remaining_quota,
    update_used_quota, register_employee, get_individual_report,
    get_overtime_breakers, get_all_employee_tids,
    clear_ghost_sessions_db, get_daily_summary,
    get_office_location, get_office_ip,
    detect_and_assign_shift, is_within_restricted_time,
    calculate_performance_scores, get_queue_count,
    record_deduction, get_all_shifts, reset_quota_by_shift,
    is_approved_member, approve_member_db, deny_member_db,
    get_pending_count,
    save_special_break, get_special_remaining,
    submit_leave_request,
    forfeit_bonus_quota,
    remove_from_queue
)

# --- Configuration ---
load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")
ADMIN_TELEGRAM_ID = int(os.getenv("ADMIN_ID")) if os.getenv("ADMIN_ID") else 0
WEB_APP_URL = os.getenv("WEB_APP_URL")

if not TOKEN:
    raise ValueError("❌ ไม่พบ BOT_TOKEN ในไฟล์ .env")

# สร้าง Instance บอทเพียงที่เดียว
bot = telebot.TeleBot(TOKEN)

# --- Utility Menus ---
def main_menu():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add('☕ เริ่มพักเบรก', '✅ กลับมาทำงานแล้ว', '📊 ดูสถิติของฉัน', '📜 ประวัติการพัก', '📖 วิธีใช้งาน / Help')
    return markup

def confirm_identity_menu():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    markup.add(types.KeyboardButton("📍 ส่งพิกัด", request_location=True), 
               types.KeyboardButton("🌐 ยืนยันผ่าน IP ออฟฟิศ"), 
               types.KeyboardButton("🔙 ยกเลิก"))
    return markup

def admin_approval_keyboard(user_id):
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("✅ อนุมัติ", callback_data=f"appr_{user_id}"),
               types.InlineKeyboardButton("❌ ปฏิเสธ", callback_data=f"deny_{user_id}"))
    return markup

# --- 1. ระบบ Scheduler ---
def setup_scheduler(bot_instance):
    if not bot_instance: return
    scheduler = BackgroundScheduler(timezone="Asia/Bangkok")
    scheduler.add_job(func=check_overtime_job, trigger="interval", minutes=1, args=[bot_instance])
    scheduler.add_job(func=check_low_quota_job, trigger="interval", minutes=5, args=[bot_instance])
    scheduler.add_job(func=clear_ghost_sessions_db, trigger="cron", hour=4, minute=0)
    scheduler.add_job(func=send_daily_summary_to_admin, trigger="cron", hour=20, minute=0, args=[bot_instance])
    scheduler.add_job(func=auto_reset_shift_job, trigger="interval", minutes=1, args=[bot_instance])
    scheduler.add_job(func=notify_pending_approvals, trigger="interval", hours=1, args=[bot_instance])
    scheduler.start()
    return scheduler

def notify_pending_approvals(bot_instance):
    try:
        count = get_pending_count()
        if count > 0:
            bot_instance.send_message(ADMIN_TELEGRAM_ID, f"🔔 **แจ้งเตือน:** มีพนักงานใหม่รอการอนุมัติ {count} คน", parse_mode="HTML")
    except: pass

def check_low_quota_job(bot_instance):
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT telegram_id, username FROM break_logs WHERE id IN (SELECT MAX(id) FROM break_logs GROUP BY telegram_id) AND action_type = 'START'")
        active = cur.fetchall(); conn.close()
        for tid, name in active:
            rem = get_remaining_quota(tid)
            if 0 < rem <= 15: bot_instance.send_message(tid, f"⚠️ <b>ใกล้หมดโควตา:</b> เหลือ {rem} นาที", parse_mode="HTML")
    except: pass

def check_overtime_job(bot_instance):
    try:
        overtime_staff = get_overtime_breakers()
        for staff in overtime_staff:
            bot_instance.send_message(staff['tid'], f"🚨 <b>เกินเวลาพัก!</b> เกินมา {staff['over_by']} นาที", parse_mode="HTML")
    except: pass

def send_daily_summary_to_admin(bot_instance):
    try:
        total_b, total_m, top_5 = get_daily_summary()
        top_text = "\n".join([f"• {name}: {used} นาที" for name, used in top_5])
        msg = f"📊 <b>รายงานประจำวัน</b>\n✅ พักรวม: {total_b} ครั้ง\n⏳ เวลารวม: {total_m} นาที\n\n🏆 <b>Top 5:</b>\n{top_text}"
        bot_instance.send_message(ADMIN_TELEGRAM_ID, msg, parse_mode="HTML")
    except: pass

def auto_reset_shift_job(bot_instance):
    now_time = datetime.now().strftime('%H:%M')
    shifts = get_all_shifts()
    for s_id, s_name, s_start, s_end in shifts:
        if now_time == s_end:
            results = reset_quota_by_shift(s_id)
            if results:
                for tid, name, streak, bonus in results:
                    if streak > 0:
                        msg = f"🎉 <b>จบกะงานวันนี้!</b>\n━━━━━━━━━━━━━━\nคุณ {name} ทำภารกิจวินัยสำเร็จ\n🔥 สะสม Streak: {streak} วัน\n🎁 โบนัสวันนี้: {'+' + str(bonus) if bonus > 0 else '0'} นาที"
                    else:
                        msg = f"📉 <b>จบกะงานวันนี้</b>\n━━━━━━━━━━━━━━\nคุณ {name} วันนี้พักเกินเวลา\n❌ Streak ถูกล้างเป็น 0\n⚠️ นาทีโบนัสสะสมถูกริบคืน"
                    try: bot_instance.send_message(tid, msg, parse_mode="HTML")
                    except: continue
                admin_msg = f"🔄 <b>รีเซ็ตกะอัตโนมัติสำเร็จ</b>\nกะ: {s_name}\nรีเซ็ตพนักงาน: {len(results)} คน"
                bot_instance.send_message(ADMIN_TELEGRAM_ID, admin_msg, parse_mode="HTML")

# --- 2. ระบบจัดการคำสั่ง Bot (Bot Handlers) ---
def setup_bot():
    
    @bot.message_handler(commands=['start', 'reg'])
    def register_user(message):
        args = message.text.split(maxsplit=1)
        if len(args) < 2:
            bot.reply_to(message, "⚠️ พิมพ์ /reg [ชื่อจริง]"); return
        tid = message.from_user.id
        if is_employee_registered(tid):
            bot.reply_to(message, "✅ บัญชีลงทะเบียนแล้ว", reply_markup=main_menu()); return
        register_employee(tid, args[1])
        detect_and_assign_shift(tid)
        bot.send_message(ADMIN_TELEGRAM_ID, f"🆕 <b>พนักงานใหม่รออนุมัติ</b>\nID: {tid}\nชื่อ: {args[1]}", parse_mode="HTML", reply_markup=admin_approval_keyboard(tid))
        bot.send_message(message.chat.id, "✅ ส่งคำขอแล้ว โปรดรอ Admin อนุมัติ...")

    @bot.message_handler(func=lambda m: m.text == '☕ เริ่มพักเบรก')
    def btn_start_break(message):
        tid = message.from_user.id
        if is_within_restricted_time(detect_and_assign_shift(tid)): bot.reply_to(message, "🚫 ห้ามพัก 10 นาทีสุดท้ายก่อนจบกะ"); return
        if get_latest_open_break(tid): bot.reply_to(message, "⚠️ คุณอยู่ในสถานะพักอยู่แล้ว"); return
        markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
        markup.add(types.KeyboardButton("📍 เลือกเหตุผล (Web App)", web_app=types.WebAppInfo(WEB_APP_URL)), '🔙 ยกเลิก')
        bot.send_message(message.chat.id, "เลือกเหตุผลเพื่อเริ่มพัก", reply_markup=markup)

    @bot.message_handler(func=lambda m: m.text == '✅ กลับมาทำงานแล้ว')
    def handle_end_break_request(message):
        tid = message.from_user.id
        if not get_latest_open_break(tid): bot.reply_to(message, "❓ คุณยังไม่ได้เริ่มพักเลย"); return
        markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
        markup.add(types.KeyboardButton("🛡️ ยืนยันกลับเข้างาน", web_app=types.WebAppInfo(WEB_APP_URL)), '🔙 ยกเลิก')
        bot.send_message(message.chat.id, "ยืนยันอุปกรณ์เพื่อกลับเข้างาน", reply_markup=markup)

    @bot.message_handler(func=lambda m: m.text == '📊 ดูสถิติของฉัน')
    def btn_my_stats(message):
        tid = message.from_user.id
        name = get_employee_name(tid)
        rem = get_remaining_quota(tid)
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT streak_count FROM discipline_streaks WHERE telegram_id = ?", (tid,))
        row = cur.fetchone(); conn.close()
        streak = row[0] if row else 0
        msg = (f"👤 <b>{name}</b>\n🔋 โควตาคงเหลือ: <b>{rem}</b> นาที\n🔥 Streak วินัย: <b>{streak}</b> วัน")
        bot.send_message(message.chat.id, msg, parse_mode="HTML")

    @bot.message_handler(func=lambda m: m.text == '📜 ประวัติการพัก')
    def btn_history(message):
        tid = message.from_user.id
        logs = get_individual_report(tid)
        if not logs: bot.reply_to(message, "📭 ไม่มีประวัติ"); return
        report = "<b>📜 ประวัติ 5 ครั้งล่าสุด:</b>\n"
        for act, msg, ts in logs: report += f"🔹 {ts} | <b>{act}</b>\n └ {msg}\n"
        bot.send_message(message.chat.id, report, parse_mode="HTML")

    @bot.message_handler(func=lambda m: m.text == '📖 วิธีใช้งาน / Help')
    def help_command(message):
        help_text = "📖 <b>วิธีใช้งานบอทพักเบรก</b>\n1. กดเริ่มพักเบรกแล้วเลือกเหตุผล\n2. เมื่อกลับมาให้กดยืนยันตัวตนผ่านพิกัดหรือ IP\n3. ห้ามพักเกินโควตา มิเช่นนั้นจะถูกหักเงิน"
        bot.send_message(message.chat.id, help_text, parse_mode="HTML")

    @bot.message_handler(func=lambda m: m.text == '🔙 ยกเลิก')
    def handle_cancel(message):
        bot.send_message(message.chat.id, "🔙 ยกเลิกรายการแล้ว", reply_markup=main_menu())

    @bot.message_handler(func=lambda m: not is_approved_member(m.from_user.id))
    def security_gate(message):
        tid = message.from_user.id
        if not is_employee_registered(tid):
            bot.reply_to(message, "⚠️ บัญชีของคุณยังไม่ได้ลงทะเบียน โปรดใช้คำสั่ง /reg [ชื่อจริง]")
        else:
            bot.reply_to(message, "🚫 <b>สิทธิ์การใช้งานของคุณถูกระงับ</b>\nโปรดติดต่อ Admin", parse_mode="HTML")

    # 4. ฟังก์ชันประมวลผลจบการพัก (Internal)
    def internal_process_end(message):
        tid = message.from_user.id
        name = get_employee_name(tid)
        start_time = get_start_time(tid)
        if not start_time: return 
        duration = calculate_minutes(start_time)
        
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT message FROM break_logs WHERE telegram_id = ? ORDER BY id DESC LIMIT 1", (tid,))
        row = cur.fetchone()
        last_msg = row[0] if row else ""
        conn.close()

        if "พักประเภทพิเศษ" in last_msg or "ทำฟัน" in last_msg or "หาหมอ" in last_msg:
            save_break(tid, name, "END", f"จบธุระพิเศษ ใช้ไป {duration} นาที")
            is_dental = "ทำฟัน" in last_msg or "DENTAL" in last_msg
            limit = int(get_setting('quota_dental', 60)) if is_dental else int(get_setting('quota_doctor', 180))
            type_name = "ทำฟัน" if is_dental else "หาหมอ"
            special_rem = max(0, limit - duration)
            bot.send_message(tid, f"🏠 <b>จบธุระพิเศษ</b>\n🦷 {type_name} คงเหลือ: {special_rem} นาที", parse_mode="HTML", reply_markup=main_menu())
        else:
            quota_remaining = get_remaining_quota(tid)
            update_used_quota(tid, duration)
            save_break(tid, name, "END", f"พักไป {duration} นาที")
            if duration > quota_remaining:
                over_mins = duration - quota_remaining
                forfeit_bonus_quota(tid)
                record_deduction(tid, over_mins, rate=50) 
                bot.send_message(tid, f"🚨 <b>เกินเวลา!</b> หักเงินเข้ากองกลาง", parse_mode="HTML")
            bot.send_message(tid, f"✅ <b>เข้างานสำเร็จ!</b>\n🔋 คงเหลือ: {get_remaining_quota(tid)} นาที", reply_markup=main_menu(), parse_mode="HTML")
        check_and_notify_next_queue()

    # 5. จัดการข้อมูลจาก Web App
    @bot.message_handler(content_types=['web_app_data'])
    def handle_web_app_data(message):
        try:
            data = json.loads(message.web_app_data.data) 
            reason = data.get('reason', '') 
            platform = data.get('platform')
            tid = message.from_user.id
            name = get_employee_name(tid)
            device_icon = "📱 Mobile" if platform in ['android', 'ios'] else "💻 Desktop"
            
            # เช็คการลา
            if 'ลากิจ' in reason or 'ลาป่วย' in reason:
                submit_leave_request(tid, name, reason, f"แจ้งผ่านบอท ({device_icon})")
                bot.send_message(tid, f"⏳ ส่งคำขอ {reason} แล้ว", reply_markup=main_menu())
                return 

            # เช็คธุระพิเศษ
            if 'ทำฟัน' in reason or 'หาหมอ' in reason:
                limit = int(get_setting('quota_dental', 60)) if 'ทำฟัน' in reason else int(get_setting('quota_doctor', 180))
                save_special_break(tid, name, reason, "START", limit)
                bot.send_message(tid, f"🦷 เริ่ม {reason} ({limit} นาที)", reply_markup=main_menu())
                return

            # ✅ จุดแก้ไข: ถ้ามีการพักค้างอยู่ ให้ยืนยันอุปกรณ์แล้วจบการทำงาน (ไม่ให้ไหลไปเริ่มพักใหม่)
            if get_latest_open_break(tid):
                bot.send_message(message.chat.id, f"✅ ยืนยันอุปกรณ์สำเร็จ\n📍 โปรดส่งพิกัดเพื่อกลับเข้างาน", reply_markup=confirm_identity_menu())
                return 

            # เริ่มพักปกติ (เฉพาะกรณีที่ไม่มีการพักค้างอยู่)
            max_limit = int(get_setting('max_break_limit', 5))
            if get_current_breaking_count() >= max_limit:
                conn = get_connection(); cur = conn.cursor()
                cur.execute("INSERT INTO break_queue (telegram_id, full_name, reason) VALUES (?, ?, ?)", (tid, name, reason))
                conn.commit(); conn.close()
                bot.send_message(tid, f"⏳ คิวที่ {get_queue_count()}", reply_markup=main_menu())
            else:
                remove_from_queue(tid) 
                save_break(tid, name, "START", f"{reason} | {device_icon}")
                bot.send_message(tid, f"✅ เริ่มพัก: {reason}\n🔋 คงเหลือ: {get_remaining_quota(tid)} นาที", reply_markup=main_menu(), parse_mode="HTML")
        except Exception as e:
            bot.reply_to(message, f"❌ Error: {e}")

    @bot.message_handler(func=lambda m: m.text == '🌐 ยืนยันผ่าน IP ออฟฟิศ')
    def handle_ip_verification(message):
        allowed_ip = get_office_ip().strip()
        if not allowed_ip: bot.reply_to(message, "⚠️ ไม่พบ IP ออฟฟิศ"); return
        try:
            user_ip = requests.get('https://api.ipify.org?format=json', timeout=15).json().get('ip')
            if user_ip == allowed_ip:
                bot.send_message(message.chat.id, "✅ IP ถูกต้อง"); internal_process_end(message)
            else:
                bot.reply_to(message, f"🚫 IP ผิด: {user_ip}")
        except: bot.reply_to(message, "❌ ตรวจสอบ IP ไม่ได้")

    @bot.message_handler(content_types=['location'])
    def handle_location(message):
        off_lat, off_lon = get_office_location()
        u_lat, u_lon = message.location.latitude, message.location.longitude
        R = 6371000.0 
        dlat, dlon = radians(u_lat - off_lat), radians(u_lon - off_lon)
        a = sin(dlat/2)**2 + cos(radians(off_lat)) * cos(radians(u_lat)) * sin(dlon/2)**2
        distance = R * (2 * atan2(sqrt(a), sqrt(1-a)))
        if distance <= 50: internal_process_end(message)
        else: bot.reply_to(message, f"🚫 ห่างเกินไป ({int(distance)} ม.)")

    # Callback Query Handler สำหรับการอนุมัติพนักงาน
    @bot.callback_query_handler(func=lambda call: call.data.startswith(('appr_', 'deny_')))
    def handle_approval(call):
        user_id = int(call.data.split('_')[1])
        if call.data.startswith('appr_'):
            approve_member_db(user_id)
            bot.send_message(user_id, "🎊 บัญชีได้รับการอนุมัติแล้ว", reply_markup=main_menu())
            bot.edit_message_text(f"✅ อนุมัติ ID: {user_id}", call.message.chat.id, call.message.message_id)
        else:
            deny_member_db(user_id)
            bot.edit_message_text(f"❌ ปฏิเสธ ID: {user_id}", call.message.chat.id, call.message.message_id)

    return bot

def check_and_notify_next_queue():
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT id, telegram_id, full_name FROM break_queue ORDER BY id ASC LIMIT 1")
        user = cur.fetchone()
        if user:
            bot.send_message(user[1], f"🔔 **ถึงคิวแล้ว!** เริ่มพักได้ครับ", parse_mode="HTML")
            cur.execute("DELETE FROM break_queue WHERE id = ?", (user[0],))
            conn.commit()
        conn.close()
    except: pass

# ส่วนรันหลัก
if __name__ == "__main__":
    try:
        setup_bot()
        setup_scheduler(bot)
        print("🚀 Bot Service is running...")
        bot.infinity_polling(timeout=20, long_polling_timeout=5)
    except KeyboardInterrupt:
        os._exit(0)
    except Exception as e:
        with open("error_log.txt", "a", encoding="utf-8") as f:
            f.write(f"Error: {e}\n")
        os._exit(1)
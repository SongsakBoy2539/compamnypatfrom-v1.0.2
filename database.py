import sqlite3
from datetime import datetime, timedelta
import math

def get_connection():
    # ใช้ Check_same_thread=False เพื่อให้ Bot และ GUI ใช้ DB ร่วมกันได้
    conn = sqlite3.connect('company_data.db', check_same_thread=False)
    # เปิดโหมด WAL เพื่อป้องกัน Database Locked
    conn.execute('PRAGMA journal_mode=WAL')
    return conn

def init_db():
    conn = get_connection()
    cur = conn.cursor()
    
    # 1. ตารางประวัติการพัก
    cur.execute('''CREATE TABLE IF NOT EXISTS break_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER,
        username TEXT,
        action_type TEXT,
        message TEXT,
        timestamp DATETIME DEFAULT (datetime('now', 'localtime'))
    )''')
    
    # 2. ตารางพนักงาน
    cur.execute('''CREATE TABLE IF NOT EXISTS employees (
        telegram_id INTEGER PRIMARY KEY,
        full_name TEXT,
        quota_limit INTEGER DEFAULT 120,
        used_quota INTEGER DEFAULT 0,
        bonus_quota INTEGER DEFAULT 0,
        manual_approval_mode INTEGER DEFAULT 0,
        shift_id INTEGER DEFAULT 1,
        last_reset_date TEXT,
        is_approved INTEGER DEFAULT 0
    )''')
    
    # 3. ตารางตั้งค่าระบบ
    cur.execute('''CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT
    )''')
    
    # 4. ตารางคิว
    cur.execute('''CREATE TABLE IF NOT EXISTS break_queue (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER,
        full_name TEXT,
        reason TEXT,
        created_at DATETIME DEFAULT (datetime('now', 'localtime'))
    )''')
    
    # 5. ตารางกะทำงาน
    cur.execute('''CREATE TABLE IF NOT EXISTS shifts (
        shift_id INTEGER PRIMARY KEY AUTOINCREMENT,
        shift_name TEXT,
        start_time TEXT, 
        end_time TEXT
    )''')
    
    # 6. ตารางจัดการ Admin
    cur.execute('''CREATE TABLE IF NOT EXISTS admins (
        admin_id INTEGER PRIMARY KEY,
        username TEXT,
        role TEXT DEFAULT 'SUPERVISOR', 
        created_at DATETIME DEFAULT (datetime('now', 'localtime'))
    )''')

    # ข้อมูล Admin เริ่มต้น
    cur.execute('''INSERT OR IGNORE INTO admins (admin_id, username, role) VALUES (?, ?, ?)''', (1944716539, 'Songsak_Owner', 'SUPER')) 

    # 7. ตาราง KPI Evaluation V3 (20 หัวข้อใหม่)
    cur.execute('''CREATE TABLE IF NOT EXISTS admin_kpi_evaluations_v3 (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER,
        period TEXT,
        kpi_1 INTEGER, kpi_2 INTEGER, kpi_3 INTEGER, kpi_4 INTEGER, kpi_5 INTEGER,
        kpi_6 INTEGER, kpi_7 INTEGER, kpi_8 INTEGER, kpi_9 INTEGER, kpi_10 INTEGER,
        kpi_11 INTEGER, kpi_12 INTEGER, kpi_13 INTEGER, kpi_14 INTEGER, kpi_15 INTEGER,
        kpi_16 INTEGER, kpi_17 INTEGER, kpi_18 INTEGER, kpi_19 INTEGER, kpi_20 INTEGER,
        admin_comment TEXT, final_score INTEGER, evaluator_id INTEGER,
        timestamp DATETIME DEFAULT (datetime('now', 'localtime')),
        UNIQUE(telegram_id, period)
    )''')

    # 8. ตารางประวัติการหักเงิน
    cur.execute('''CREATE TABLE IF NOT EXISTS salary_deductions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER,
        amount REAL, over_minutes INTEGER, reason TEXT,
        timestamp DATETIME DEFAULT (datetime('now', 'localtime'))
    )''')

    # 9. ตารางเก็บข้อมูล Streak (สะสมวันรักษาวินัย)
    cur.execute('''CREATE TABLE IF NOT EXISTS discipline_streaks (
        telegram_id INTEGER PRIMARY KEY,
        streak_count INTEGER DEFAULT 0,
        last_success_date TEXT
    )''')

    # 10. ตารางจัดการการลา (Leave Management)
    cur.execute('''CREATE TABLE IF NOT EXISTS leave_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telegram_id INTEGER,
        full_name TEXT,
        leave_type TEXT,
        leave_date TEXT,
        status TEXT DEFAULT 'PENDING',
        reason TEXT,
        timestamp DATETIME DEFAULT (datetime('now', 'localtime'))
    )''')

    cur.execute("INSERT OR IGNORE INTO shifts (shift_id, shift_name, start_time, end_time) VALUES (1, 'กะเช้า', '08:25', '20:25')")
    cur.execute("INSERT OR IGNORE INTO shifts (shift_id, shift_name, start_time, end_time) VALUES (2, 'กะดึก', '20:25', '08:25')")
    
    conn.commit()
    conn.close()
    upgrade_db_schema()

def upgrade_db_schema():
    conn = get_connection(); cur = conn.cursor()
    migrations = [
        "ALTER TABLE employees ADD COLUMN quota_limit INTEGER DEFAULT 120",
        "ALTER TABLE employees ADD COLUMN used_quota INTEGER DEFAULT 0",
        "ALTER TABLE employees ADD COLUMN bonus_quota INTEGER DEFAULT 0",
        "ALTER TABLE employees ADD COLUMN manual_approval_mode INTEGER DEFAULT 0",
        "ALTER TABLE employees ADD COLUMN shift_id INTEGER DEFAULT 1",
        "ALTER TABLE employees ADD COLUMN last_reset_date TEXT",
        "ALTER TABLE employees ADD COLUMN is_approved INTEGER DEFAULT 0"
    ]
    for sql in migrations:
        try: cur.execute(sql)
        except: pass
    conn.commit(); conn.close()

# --- ส่วนที่ 1: ดึงข้อมูลพนักงาน ---
def get_employee_name(tid):
    conn = get_connection(); cur = conn.cursor()
    try:
        cur.execute("SELECT full_name FROM employees WHERE telegram_id = ?", (tid,))
        row = cur.fetchone()
        return row[0] if row else "Unknown"
    except: return "Unknown"
    finally: conn.close()

def is_employee_registered(tid):
    conn = get_connection(); cur = conn.cursor()
    cur.execute("SELECT 1 FROM employees WHERE telegram_id = ?", (tid,))
    res = cur.fetchone(); conn.close(); return res is not None

def is_approved_member(tid):
    conn = get_connection(); cur = conn.cursor()
    cur.execute("SELECT is_approved FROM employees WHERE telegram_id = ?", (tid,))
    row = cur.fetchone(); conn.close()
    return row and row[0] == 1

def deactivate_employee_db(tid):
    """สั่งเตะพนักงานออก (ปิดการใช้งาน)"""
    conn = get_connection(); cur = conn.cursor()
    try:
        cur.execute("UPDATE employees SET is_approved = -1 WHERE telegram_id = ?", (tid,))
        cur.execute("DELETE FROM break_queue WHERE telegram_id = ?", (tid,))
        conn.commit(); return True
    except: return False
    finally: conn.close()

# --- ส่วนที่ 2: ระบบจัดการการพักเบรกและคิว ---
def save_break(tid, username, action, msg):
    conn = get_connection(); cur = conn.cursor()
    cur.execute("INSERT INTO break_logs (telegram_id, username, action_type, message) VALUES (?, ?, ?, ?)", (tid, username, action, msg))
    conn.commit(); conn.close()

def get_latest_open_break(tid):
    conn = get_connection(); cur = conn.cursor()
    cur.execute("SELECT action_type FROM break_logs WHERE telegram_id = ? ORDER BY id DESC LIMIT 1", (tid,))
    row = cur.fetchone(); conn.close(); return row and row[0] == 'START'

def get_start_time(tid):
    conn = get_connection(); cur = conn.cursor()
    cur.execute("SELECT timestamp FROM break_logs WHERE telegram_id = ? AND action_type = 'START' ORDER BY id DESC LIMIT 1", (tid,))
    row = cur.fetchone(); conn.close(); return row[0] if row else None

def get_current_breaking_count():
    conn = get_connection(); cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM (SELECT telegram_id FROM break_logs GROUP BY telegram_id HAVING id = MAX(id) AND action_type = 'START')")
    count = cur.fetchone()[0]; conn.close(); return count

def get_queue_count():
    conn = get_connection(); cur = conn.cursor()
    count = cur.execute("SELECT COUNT(*) FROM break_queue").fetchone()[0]; conn.close(); return count

def remove_from_queue(tid):
    """ลบพนักงานออกจากคิวพักเบรก"""
    conn = get_connection(); cur = conn.cursor()
    try:
        cur.execute("DELETE FROM break_queue WHERE telegram_id = ?", (tid,))
        conn.commit(); return True
    except: return False
    finally: conn.close()

# --- ส่วนที่ 3: ระบบโควตาและการเงิน ---
def get_remaining_quota(tid):
    conn = get_connection(); cur = conn.cursor()
    cur.execute("SELECT quota_limit, used_quota, bonus_quota FROM employees WHERE telegram_id = ?", (tid,))
    row = cur.fetchone(); conn.close()
    if not row: return 0
    return max(0, (row[0] + row[2]) - row[1])

def update_used_quota(tid, minutes):
    conn = get_connection(); cur = conn.cursor()
    cur.execute("UPDATE employees SET used_quota = used_quota + ? WHERE telegram_id = ?", (minutes, tid))
    conn.commit(); conn.close()

def record_deduction(tid, over_mins, rate=50):
    conn = get_connection(); cur = conn.cursor()
    amount = over_mins * rate
    reason = f"พักเกินเวลา {over_mins} นาที (นาทีละ {rate} บาท)"
    try:
        cur.execute("INSERT INTO salary_deductions (telegram_id, amount, over_minutes, reason) VALUES (?, ?, ?, ?)",
                    (tid, amount, over_mins, reason))
        conn.commit(); return amount
    except: return 0
    finally: conn.close()

def adjust_employee_quota(tid, amount, reason="Admin Adjustment"):
    conn = get_connection(); cur = conn.cursor()
    try:
        cur.execute("SELECT full_name FROM employees WHERE telegram_id = ?", (tid,))
        real_name = cur.fetchone()[0]
        cur.execute("UPDATE employees SET bonus_quota = bonus_quota + ? WHERE telegram_id = ?", (amount, tid))
        cur.execute("INSERT INTO break_logs (telegram_id, username, action_type, message) VALUES (?, ?, 'ADJUST', ?)", 
                    (tid, real_name, f"{reason} ({amount} นาที)"))
        conn.commit(); return True
    except: return False
    finally: conn.close()

def forfeit_bonus_quota(tid):
    """ริบนาทีโบนัสคืนทันทีเมื่อทำผิดวินัย"""
    conn = get_connection(); cur = conn.cursor()
    try:
        cur.execute("UPDATE employees SET bonus_quota = 0 WHERE telegram_id = ?", (tid,))
        cur.execute("INSERT INTO break_logs (telegram_id, username, action_type, message) VALUES (?, 'System', 'FORFEIT', '⚠️ ริบนาทีโบนัสคืนเนื่องจากทำผิดกฎ')", (tid,))
        conn.commit(); return True
    except: return False
    finally: conn.close()

# --- ส่วนที่ 4: ระบบ IP / Location / Settings ---
def get_setting(key, default):
    conn = get_connection(); cur = conn.cursor()
    cur.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = cur.fetchone(); conn.close(); return row[0] if row else default

def set_setting(key, value):
    conn = get_connection(); cur = conn.cursor()
    cur.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
    conn.commit(); conn.close()

def get_office_ip(): return str(get_setting('office_ip', ""))

def get_office_location():
    try:
        lat = float(get_setting('office_lat', 13.75))
        lon = float(get_setting('office_lon', 100.50))
        return lat, lon
    except: return 13.75, 100.50

# --- ส่วนที่ 5: ระบบกะทำงาน ---
def detect_and_assign_shift(tid):
    conn = get_connection(); cur = conn.cursor()
    now_time = datetime.now().strftime('%H:%M')
    detected_shift = 2 if (now_time >= "20:25" or now_time <= "08:25") else 1
    cur.execute("UPDATE employees SET shift_id = ? WHERE telegram_id = ?", (detected_shift, tid))
    conn.commit(); conn.close(); return detected_shift

def get_employee_shift_name(tid_or_name):
    conn = get_connection(); cur = conn.cursor()
    if str(tid_or_name).isdigit():
        cur.execute("SELECT s.shift_name FROM employees e JOIN shifts s ON e.shift_id = s.shift_id WHERE e.telegram_id = ?", (tid_or_name,))
    else:
        cur.execute("SELECT s.shift_name FROM employees e JOIN shifts s ON e.shift_id = s.shift_id WHERE e.full_name = ?", (tid_or_name,))
    row = cur.fetchone(); conn.close(); return row[0] if row else "ไม่ระบุกะ"

def get_all_shifts():
    conn = get_connection(); cur = conn.cursor()
    cur.execute("SELECT shift_id, shift_name, start_time, end_time FROM shifts")
    rows = cur.fetchall(); conn.close(); return rows

def update_employee_shift(tid, shift_id):
    conn = get_connection(); cur = conn.cursor()
    try:
        cur.execute("UPDATE employees SET shift_id = ? WHERE telegram_id = ?", (shift_id, tid))
        conn.commit(); return True
    except: return False
    finally: conn.close()

def is_within_restricted_time(shift_id):
    """ตรวจสอบว่าเวลาปัจจุบันอยู่ในช่วง 10 นาทีสุดท้ายก่อนจบกะหรือไม่"""
    now_time = datetime.now().strftime('%H:%M')
    if shift_id == 1 and "20:15" <= now_time <= "20:25": return True
    if shift_id == 2 and "08:15" <= now_time <= "08:25": return True
    return False

# --- ส่วนที่ 6: ระบบจัดการสมาชิกและ KPI ---
def register_employee(tid, name):
    conn = get_connection(); cur = conn.cursor()
    cur.execute("INSERT OR IGNORE INTO employees (telegram_id, full_name, shift_id, is_approved) VALUES (?, ?, 1, 0)", (tid, name))
    conn.commit(); conn.close()

def approve_member_db(tid):
    conn = get_connection(); cur = conn.cursor()
    cur.execute("UPDATE employees SET is_approved = 1 WHERE telegram_id = ?", (tid,))
    conn.commit(); conn.close(); return True

def deny_member_db(tid):
    conn = get_connection(); cur = conn.cursor()
    cur.execute("DELETE FROM employees WHERE telegram_id = ?", (tid,))
    conn.commit(); conn.close(); return True

def get_pending_count():
    conn = get_connection(); cur = conn.cursor()
    count = cur.execute("SELECT COUNT(*) FROM employees WHERE is_approved = 0").fetchone()[0]
    conn.close(); return count

def get_pending_approvals_list():
    conn = get_connection(); cur = conn.cursor()
    cur.execute("SELECT telegram_id, full_name, shift_id FROM employees WHERE is_approved = 0")
    rows = cur.fetchall(); conn.close(); return rows

def submit_kpi_v3(data):
    conn = get_connection(); cur = conn.cursor()
    fields = ", ".join(data.keys()); placeholders = ", ".join(["?" for _ in data])
    sql = f"INSERT OR REPLACE INTO admin_kpi_evaluations_v3 ({fields}) VALUES ({placeholders})"
    try: cur.execute(sql, list(data.values())); conn.commit(); return True
    except: return False
    finally: conn.close()

# --- ส่วนที่ 7: ระบบวันลา (Leave) ---
def submit_leave_request(tid, name, l_type, reason):
    conn = get_connection(); cur = conn.cursor()
    today = datetime.now().strftime('%Y-%m-%d')
    cur.execute("INSERT INTO leave_requests (telegram_id, full_name, leave_type, leave_date, reason) VALUES (?, ?, ?, ?, ?)",
                (tid, name, l_type, today, reason))
    conn.commit(); conn.close()

def get_pending_leaves():
    conn = get_connection(); cur = conn.cursor()
    cur.execute("SELECT id, telegram_id, full_name, leave_type, reason FROM leave_requests WHERE status = 'PENDING'")
    rows = cur.fetchall(); conn.close(); return rows

def update_leave_status(request_id, new_status):
    conn = get_connection(); cur = conn.cursor()
    cur.execute("UPDATE leave_requests SET status = ? WHERE id = ?", (new_status, request_id))
    conn.commit(); conn.close()

def is_on_leave_today(tid):
    conn = get_connection(); cur = conn.cursor()
    today = datetime.now().strftime('%Y-%m-%d')
    cur.execute("SELECT 1 FROM leave_requests WHERE telegram_id = ? AND leave_date = ? AND status = 'APPROVED'", (tid, today))
    res = cur.fetchone(); conn.close(); return res is not None

# --- ส่วนที่ 8: รายงานและ Utility ---
def fetch_logs(search_query=None, status_filter=None):
    conn = get_connection(); cur = conn.cursor()
    query = "SELECT username, action_type, timestamp, message FROM break_logs WHERE 1=1"
    params = []
    if search_query:
        query += " AND (username LIKE ? OR message LIKE ?)"
        params.extend([f"%{search_query}%", f"%{search_query}%"])
    if status_filter and status_filter != "ทั้งหมด":
        query += " AND action_type = ?"
        params.append(status_filter)
    cur.execute(query + " ORDER BY id DESC LIMIT 50", params)
    data = cur.fetchall(); conn.close(); return data

def get_dashboard_stats():
    conn = get_connection(); cur = conn.cursor()
    total = cur.execute("SELECT COUNT(*) FROM employees WHERE is_approved = 1").fetchone()[0]
    limit = int(get_setting('daily_quota', 120))
    overtime = cur.execute("SELECT COUNT(*) FROM employees WHERE used_quota > ? AND is_approved = 1", (limit,)).fetchone()[0]
    breaking = get_current_breaking_count()
    conn.close(); return total, breaking, overtime

def verify_admin_login(admin_id):
    conn = get_connection(); cur = conn.cursor()
    cur.execute("SELECT role, username FROM admins WHERE admin_id = ?", (admin_id,))
    row = cur.fetchone(); conn.close()
    if row: return True, row[0], row[1]
    return False, None, None

def get_all_employee_tids():
    conn = get_connection(); cur = conn.cursor()
    cur.execute("SELECT telegram_id FROM employees WHERE is_approved = 1")
    tids = [row[0] for row in cur.fetchall()]; conn.close(); return tids

def get_daily_summary():
    conn = get_connection(); cur = conn.cursor()
    today = datetime.now().strftime('%Y-%m-%d')
    breaks = cur.execute("SELECT COUNT(*) FROM break_logs WHERE timestamp LIKE ? AND action_type = 'START'", (f"{today}%",)).fetchone()[0]
    total_m = sum([row[0] for row in cur.execute("SELECT used_quota FROM employees WHERE is_approved = 1").fetchall()])
    top = cur.execute("SELECT full_name, used_quota FROM employees WHERE used_quota > 0 AND is_approved = 1 ORDER BY used_quota DESC LIMIT 5").fetchall()
    conn.close(); return breaks, total_m, top

def calculate_performance_scores():
    conn = get_connection(); cur = conn.cursor(); limit = int(get_setting('daily_quota', 120))
    employees = cur.execute("SELECT full_name, used_quota FROM employees WHERE is_approved = 1").fetchall()
    perf = []
    for name, used in employees:
        score = max(0, 100 - (used - limit)) if used > limit else 100
        status = "ดีเยี่ยม" if score >= 95 else "ปกติ" if score >= 70 else "ควรปรับปรุง"
        perf.append((name, used, score, status))
    conn.close(); return perf

def get_admin_list():
    conn = get_connection(); cur = conn.cursor()
    cur.execute("SELECT admin_id, username, role FROM admins ORDER BY role DESC")
    rows = cur.fetchall(); conn.close(); return rows

def save_special_break(tid, username, break_type, action, limit_minutes):
    conn = get_connection(); cur = conn.cursor()
    msg = f"พักประเภทพิเศษ: {break_type} (โควตาเฉพาะ {limit_minutes} นาที)"
    cur.execute("INSERT INTO break_logs (telegram_id, username, action_type, message) VALUES (?, ?, ?, ?)", (tid, username, action, msg))
    conn.commit(); conn.close()

def get_individual_report(tid):
    conn = get_connection(); cur = conn.cursor()
    try:
        cur.execute("""SELECT action_type, message, timestamp FROM break_logs 
                       WHERE telegram_id = ? ORDER BY id DESC LIMIT 5""", (tid,))
        return cur.fetchall()
    except: return []
    finally: conn.close()

def get_special_remaining(tid, break_type, limit_minutes):
    conn = get_connection(); cur = conn.cursor()
    try:
        today = datetime.now().strftime('%Y-%m-%d')
        cur.execute("""SELECT timestamp FROM break_logs 
                       WHERE telegram_id = ? AND message LIKE ? AND action_type = 'START' 
                       AND timestamp LIKE ? ORDER BY id DESC LIMIT 1""", 
                    (tid, f"%{break_type}%", f"{today}%"))
        row = cur.fetchone()
        if not row: return limit_minutes
        start_time = datetime.strptime(row[0], '%Y-%m-%d %H:%M:%S')
        duration = int((datetime.now() - start_time).total_seconds() / 60)
        return max(0, limit_minutes - duration)
    except: return 0
    finally: conn.close()

def predict_wait_time():
    conn = get_connection(); cur = conn.cursor()
    try:
        cur.execute("""SELECT timestamp FROM break_logs 
                       WHERE id IN (SELECT MAX(id) FROM break_logs GROUP BY telegram_id) 
                       AND action_type = 'START'""")
        starts = cur.fetchall()
        if not starts: return 0
        now = datetime.now()
        times = [max(1, 15 - int((now - datetime.strptime(s[0], '%Y-%m-%d %H:%M:%S')).total_seconds() / 60)) for s in starts]
        return min(times) if times else 5
    except: return 5
    finally: conn.close()

def manual_clear_ghost_session(tid):
    """สั่งจบเบรกให้พนักงานรายคน (กรณีลืมกดจบเบรก)"""
    conn = get_connection(); cur = conn.cursor()
    try:
        cur.execute("SELECT full_name FROM employees WHERE telegram_id = ?", (tid,))
        name = cur.fetchone()[0]
        cur.execute("INSERT INTO break_logs (telegram_id, username, action_type, message) VALUES (?, ?, 'END', '⚠️ Admin Manual Clear')", (tid, name))
        conn.commit(); return True
    except: return False
    finally: conn.close()

# --- ส่วนที่ 9: Streak & Reset ---
def update_discipline_streak(tid):
    conn = get_connection(); cur = conn.cursor()
    today = datetime.now().strftime('%Y-%m-%d')
    yesterday = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')
    limit = int(get_setting('daily_quota', 120))
    cur.execute("SELECT used_quota FROM employees WHERE telegram_id = ?", (tid,))
    row_used = cur.fetchone()
    used = row_used[0] if row_used else 0
    
    if used <= limit:
        cur.execute("SELECT streak_count, last_success_date FROM discipline_streaks WHERE telegram_id = ?", (tid,))
        row = cur.fetchone()
        if not row:
            cur.execute("INSERT INTO discipline_streaks (telegram_id, streak_count, last_success_date) VALUES (?, 1, ?)", (tid, today))
            new_streak = 1
        else:
            streak, last_date = row
            new_streak = (streak + 1) if last_date == yesterday else 1
            cur.execute("UPDATE discipline_streaks SET streak_count = ?, last_success_date = ? WHERE telegram_id = ?", (new_streak, today, tid))
        if new_streak % 5 == 0:
            bonus = 15
            cur.execute("UPDATE employees SET bonus_quota = bonus_quota + ? WHERE telegram_id = ?", (bonus, tid))
            conn.commit(); conn.close(); return new_streak, bonus
    else:
        # พักเกิน! ล้าง Streak และริบโบนัส
        cur.execute("UPDATE discipline_streaks SET streak_count = 0 WHERE telegram_id = ?", (tid,))
        cur.execute("UPDATE employees SET bonus_quota = 0 WHERE telegram_id = ?", (tid,))
        cur.execute("INSERT INTO break_logs (telegram_id, username, action_type, message) VALUES (?, 'System', 'FORFEIT', '⚠️ ริบนาทีโบนัสคืนเนื่องจากทำผิดกฎ')", (tid,))
    
    conn.commit(); conn.close(); return 0, 0

def reset_quota_by_shift(shift_id):
    conn = get_connection(); cur = conn.cursor()
    today = datetime.now().strftime('%Y-%m-%d'); now_ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    try:
        cur.execute("SELECT telegram_id, full_name FROM employees WHERE shift_id = ?", (shift_id,))
        employees = cur.fetchall()
        results = []
        for tid, name in employees:
            streak, bonus = update_discipline_streak(tid)
            results.append((tid, name, streak, bonus))
            cur.execute("INSERT INTO break_logs (telegram_id, username, action_type, message, timestamp) VALUES (?, ?, 'SYSTEM_RESET', '🔄 รีเซ็ตเวลาพักอัตโนมัติ', ?)", (tid, name, now_ts))
        cur.execute("UPDATE employees SET used_quota = 0, last_reset_date = ? WHERE shift_id = ?", (today, shift_id))
        conn.commit(); return results
    except: return []
    finally: conn.close()

def calculate_minutes(start_str):
    if not start_str: return 0
    try:
        diff = datetime.now() - datetime.strptime(start_str, '%Y-%m-%d %H:%M:%S')
        return int(diff.total_seconds() / 60)
    except: return 0

def get_overtime_breakers():
    conn = get_connection(); cur = conn.cursor(); limit = int(get_setting('daily_quota', 120))
    cur.execute("SELECT telegram_id, username, timestamp FROM break_logs WHERE id IN (SELECT MAX(id) FROM break_logs GROUP BY telegram_id) AND action_type = 'START'")
    active = cur.fetchall(); conn.close(); overtime = []; now = datetime.now()
    for tid, name, start in active:
        try:
            diff = int((now - datetime.strptime(start, '%Y-%m-%d %H:%M:%S')).total_seconds() / 60)
            if diff > limit: overtime.append({'tid': tid, 'name': name, 'minutes': diff, 'over_by': diff - limit})
        except: pass
    return overtime

def clear_ghost_sessions_db():
    conn = get_connection(); cur = conn.cursor()
    cur.execute("INSERT INTO break_logs (telegram_id, username, action_type, message) SELECT telegram_id, username, 'END', '⚠️ Ghost Session Auto-Clear' FROM break_logs WHERE id IN (SELECT MAX(id) FROM break_logs GROUP BY telegram_id) AND action_type = 'START'")
    conn.commit(); conn.close(); return True
# --- ฟังก์ชันจัดการผู้ดูแลระบบ (ดึงกลับคืนเพื่อให้ Dashboard ทำงานได้) ---

def add_new_admin(admin_id, username, role='SUPERVISOR'):
    """เพิ่ม Admin คนใหม่เข้าสู่ระบบ"""
    conn = get_connection(); cur = conn.cursor()
    try:
        cur.execute("INSERT OR REPLACE INTO admins (admin_id, username, role) VALUES (?, ?, ?)", 
                    (admin_id, username, role))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error in add_new_admin: {e}")
        return False
    finally:
        conn.close()

def remove_admin(admin_id):
    """ลบ Admin ออกจากระบบ (ยกเว้นสิทธิ์ SUPER)"""
    conn = get_connection(); cur = conn.cursor()
    try:
        # ห้ามลบ SUPER Admin เพื่อป้องกันระบบล็อคตัวเอง
        cur.execute("DELETE FROM admins WHERE admin_id = ? AND role != 'SUPER'", (admin_id,))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error in remove_admin: {e}")
        return False
    finally:
        conn.close()

def get_admin_list():
    """ดึงรายชื่อ Admin ทั้งหมด"""
    conn = get_connection(); cur = conn.cursor()
    try:
        cur.execute("SELECT admin_id, username, role FROM admins ORDER BY role DESC")
        return cur.fetchall()
    except:
        return []
    finally:
        conn.close()
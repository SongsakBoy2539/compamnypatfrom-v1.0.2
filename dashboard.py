import customtkinter as ctk
from tkinter import ttk, messagebox, filedialog
import csv
import json
from datetime import datetime
from database import (
    fetch_logs, get_setting, set_setting, 
    get_dashboard_stats, get_all_employee_tids,
    get_daily_summary, calculate_performance_scores,
    predict_wait_time, get_employee_shift_name,
    adjust_employee_quota, get_queue_count,
    get_employee_name,
    get_connection, verify_admin_login,
    add_new_admin, remove_admin, get_admin_list,
    update_employee_shift,
    is_approved_member,
    get_pending_count,
    approve_member_db, deny_member_db,
    get_pending_approvals_list,
    submit_kpi_v3,
    deactivate_employee_db,
    manual_clear_ghost_session,
    get_individual_report # เพิ่มการดึงประวัติรายคน
)

class LoginWindow(ctk.CTk):
    def __init__(self, on_success):
        super().__init__()
        self.title("Security Check | Admin Access")
        self.geometry("400x350")
        self.on_success = on_success
        ctk.set_appearance_mode("dark")
        
        self.header_label = ctk.CTkLabel(self, text="🔐 เข้าสู่ระบบ Admin", font=("Segoe UI", 24, "bold"))
        self.header_label.pack(pady=(40, 20))
        
        self.id_entry = ctk.CTkEntry(self, placeholder_text="กรอก Telegram ID ของคุณ", width=280, height=40)
        self.id_entry.pack(pady=10)
        
        self.login_btn = ctk.CTkButton(self, text="ยืนยันตัวตนเข้าใช้งาน", font=("Segoe UI", 14, "bold"), 
                                       height=45, width=280, command=self.check_auth)
        self.login_btn.pack(pady=25)

    def check_auth(self):
        admin_id_raw = self.id_entry.get()
        if not admin_id_raw.isdigit():
            messagebox.showerror("Error", "กรุณากรอกตัวเลข ID เท่านั้น")
            return
        is_valid, role, name = verify_admin_login(int(admin_id_raw))
        if is_valid:
            messagebox.showinfo("สำเร็จ", f"ยินดีต้อนรับคุณ {name}\nระดับสิทธิ์: {role}")
            self.destroy()
            self.on_success(int(admin_id_raw), role)
        else:
            messagebox.showerror("ปฏิเสธ", "ขออภัย! ID นี้ไม่มีสิทธิ์เข้าถึงระบบ Dashboard")

class AppDashboard(ctk.CTk):
    def __init__(self, admin_id, role, bot_instance):
        super().__init__()
        self.current_admin_id = admin_id
        self.current_role = role
        self.bot = bot_instance
        self.update_task = None 

        self.title(f"Company Management Platform | Role: {self.current_role}")
        self.geometry("1400x850") 
        ctk.set_appearance_mode("dark")
        
        self.protocol("WM_DELETE_WINDOW", self.on_closing)

        # --- Header ---
        self.header_frame = ctk.CTkFrame(self, height=80, corner_radius=0)
        self.header_frame.pack(side="top", fill="x")
        self.title_label = ctk.CTkLabel(self.header_frame, text="🕒 Live Monitor & Full Management", font=("Segoe UI", 28, "bold"))
        self.title_label.pack(pady=20, padx=30, side="left")

        # --- Stats Cards ---
        self.stats_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.stats_frame.pack(side="top", fill="x", padx=30, pady=10)
        self.card_total = self.create_stat_card(self.stats_frame, "พนักงานทั้งหมด", "0 คน", "#1f538d")
        self.card_breaking = self.create_stat_card(self.stats_frame, "กำลังพักตอนนี้", "0 / 5 คน", "#e67e22")
        self.card_pending = self.create_stat_card(self.stats_frame, "รออนุมัติสมาชิก", "0 คน", "#f39c12")
        self.card_overtime = self.create_stat_card(self.stats_frame, "พักเกินโควตา", "0 คน", "#c0392b")

        # --- Toolbar ---
        self.toolbar_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.toolbar_frame.pack(side="top", fill="x", padx=30, pady=5)
        self.search_var = ctk.StringVar()
        self.search_entry = ctk.CTkEntry(self.toolbar_frame, placeholder_text="🔍 ค้นหาพนักงาน...", width=300, textvariable=self.search_var)
        self.search_entry.pack(side="left", padx=(0, 10))
        self.search_var.trace_add("write", lambda *args: self.update_dashboard())
        self.filter_var = ctk.StringVar(value="ทั้งหมด")
        self.filter_menu = ctk.CTkComboBox(self.toolbar_frame, values=["ทั้งหมด", "START", "END"], variable=self.filter_var, command=lambda v: self.update_dashboard())
        self.filter_menu.pack(side="left")

        # --- Table Area ---
        self.table_frame = ctk.CTkFrame(self, corner_radius=15)
        self.table_frame.pack(pady=10, padx=30, fill="both", expand=True)
        self.setup_treeview() 

        # --- Action Buttons ---
        self.action_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.action_frame.pack(side="top", fill="x", padx=30, pady=10)
        
        ctk.CTkButton(self.action_frame, text="📥 Export CSV", fg_color="#27ae60", width=120, command=self.export_to_csv).pack(side="left", padx=2)
        ctk.CTkButton(self.action_frame, text="📢 Broadcast", fg_color="#2980b9", width=120, command=self.open_broadcast_window).pack(side="left", padx=2)
        self.approve_btn = ctk.CTkButton(self.action_frame, text="✅ อนุมัติสมาชิก", fg_color="#e67e22", width=120, command=self.open_approval_management_window)
        self.approve_btn.pack(side="left", padx=2)
        self.leave_btn = ctk.CTkButton(self.action_frame, text="📅 จัดการวันลา", fg_color="#9b59b6", width=120, command=self.open_leave_management_window)
        self.leave_btn.pack(side="left", padx=2)
        self.emp_manage_btn = ctk.CTkButton(self.action_frame, text="👥 สถานะพนักงาน", fg_color="#c0392b", width=120, command=self.open_employee_manage_window)
        self.emp_manage_btn.pack(side="left", padx=2)
        self.clear_ghost_btn = ctk.CTkButton(self.action_frame, text="🧹 เคลียร์สถานะค้าง", fg_color="#f39c12", width=120, command=self.manual_ghost_clear)
        self.clear_ghost_btn.pack(side="left", padx=2)

        self.settings_btn = ctk.CTkButton(self.action_frame, text="🛠️ ตั้งค่า", fg_color="#8e44ad", width=90, command=self.open_settings_window)
        self.settings_btn.pack(side="right", padx=2)
        self.admin_manage_btn = ctk.CTkButton(self.action_frame, text="⚙️ สิทธิ์", fg_color="#16a085", width=90, command=self.open_admin_management)
        self.admin_manage_btn.pack(side="right", padx=2)
        self.evaluation_btn = ctk.CTkButton(self.action_frame, text="⭐ ประเมิน", fg_color="#f1c40f", text_color="black", width=90, command=self.open_evaluation_window)
        self.evaluation_btn.pack(side="right", padx=2)
        self.analytics_btn = ctk.CTkButton(self.action_frame, text="📊 Analytics", fg_color="#3498db", width=90, command=self.open_analytics_window)
        self.analytics_btn.pack(side="right", padx=2)
        self.finance_btn = ctk.CTkButton(self.action_frame, text="💰 การเงิน", fg_color="#d35400", width=90, command=self.open_finance_window)
        self.finance_btn.pack(side="right", padx=2)
        self.shift_btn = ctk.CTkButton(self.action_frame, text="📅 กะ", fg_color="#7f8c8d", width=90, command=self.open_shift_manage_window)
        self.shift_btn.pack(side="right", padx=2)

        self.apply_rbac_permissions()
        self.update_dashboard()

    def create_stat_card(self, parent, title, value, color):
        card = ctk.CTkFrame(parent, corner_radius=15, border_width=2, border_color=color)
        card.pack(side="left", padx=10, expand=True, fill="both")
        ctk.CTkLabel(card, text=title, font=("Segoe UI", 13)).pack(pady=(10, 0))
        val_label = ctk.CTkLabel(card, text=value, font=("Segoe UI", 22, "bold"), text_color=color)
        val_label.pack(pady=(5, 10))
        return val_label

    def setup_treeview(self):
        style = ttk.Style()
        style.theme_use("default")
        style.configure("Treeview", background="#2b2b2b", foreground="white", rowheight=35, fieldbackground="#2b2b2b", borderwidth=0, font=("Segoe UI", 11))
        style.configure("Treeview.Heading", background="#333333", foreground="white", relief="flat", font=("Segoe UI", 12, "bold"))
        columns = ("time", "name", "shift", "status", "duration", "message")
        self.tree = ttk.Treeview(self.table_frame, columns=columns, show="headings")
        headers = ["เวลาบันทึก", "พนักงาน", "กะทำงาน", "สถานะ", "ระยะเวลา", "เหตุผล/ข้อมูลเพิ่มเติม"]
        widths = [160, 180, 110, 90, 100, 380] 
        for col, head, w in zip(columns, headers, widths):
            self.tree.heading(col, text=head, anchor="center")
            self.tree.column(col, width=w, anchor="center" if col not in ["name", "message"] else "w")
        self.tree.pack(fill="both", expand=True, padx=10, pady=10)
        self.tree.bind("<Double-1>", self.on_tree_double_click)
        self.tree.tag_configure('START', foreground="#ffcc00") 
        self.tree.tag_configure('END', foreground="#00ff88")
        self.tree.tag_configure('OVERTIME', foreground="#ff4d4d")

    def on_tree_double_click(self, event):
        item_id = self.tree.selection()
        if not item_id: return
        item = self.tree.item(item_id[0])
        full_display_name = item["values"][1]
        name = full_display_name.replace("⏳ [รออนุมัติ] ", "")
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT telegram_id FROM employees WHERE full_name = ?", (name,))
        res = cur.fetchone(); conn.close()
        if res: self.show_individual_history(res[0], name)

    def show_individual_history(self, tid, name):
        win = ctk.CTkToplevel(self); win.title(f"📜 ประวัติ: {name}"); win.geometry("700x500")
        win.attributes('-topmost', True); win.grab_set()
        tree = ttk.Treeview(win, columns=("t", "a", "m"), show="headings")
        tree.heading("t", text="เวลา"); tree.heading("a", text="ประเภท"); tree.heading("m", text="ข้อมูล")
        tree.column("t", width=150); tree.column("a", width=80); tree.column("m", width=400)
        tree.pack(fill="both", expand=True, padx=10, pady=10)
        logs = get_individual_report(tid)
        for act, msg, ts in logs: tree.insert("", "end", values=(ts, act, msg))

    def update_dashboard(self):
        try:
            if not self.winfo_exists(): return
            if self.update_task is not None:
                try: self.after_cancel(self.update_task)
                except: pass
                self.update_task = None
            total, breaking, overtime = get_dashboard_stats()
            max_limit = get_setting('max_break_limit', 5)
            self.card_total.configure(text=f"{total} คน")
            self.card_breaking.configure(text=f"{breaking} / {max_limit} คน\n(รอ {get_queue_count()} คน)")
            self.card_pending.configure(text=f"{get_pending_count()} คน")
            self.card_overtime.configure(text=f"{overtime} คน")
            for i in self.tree.get_children(): self.tree.delete(i)
            logs = fetch_logs(search_query=self.search_var.get(), status_filter=self.filter_var.get())
            quota_limit = int(get_setting('daily_quota', 120))
            for log in logs:
                shift_name = get_employee_shift_name(log[0])
                duration_val, tag = "-", log[1]
                is_appr = True
                try:
                    conn = get_connection(); cur = conn.cursor()
                    cur.execute("SELECT is_approved FROM employees WHERE full_name = ?", (log[0],))
                    res = cur.fetchone()
                    if res and res[0] == 0: is_appr = False
                    conn.close()
                except: pass
                appr_prefix = "" if is_appr else "⏳ [รออนุมัติ] "
                display_name = f"{appr_prefix}{log[0]}"
                if log[1] == "END" and "พักไป" in log[3]:
                    duration_val = log[3].replace("พักไป ", "")
                    try:
                        mins = int(duration_val.split(" ")[0])
                        if mins > quota_limit: tag = 'OVERTIME'
                    except: pass
                self.tree.insert("", "end", values=(log[2], display_name, shift_name, log[1], duration_val, log[3]), tags=(tag,))
            if self.winfo_exists(): self.update_task = self.after(5000, self.update_dashboard)
        except Exception: pass

    def manual_ghost_clear(self):
        win = ctk.CTkToplevel(self); win.title("🧹 เลือกพนักงานที่ลืมกดจบเบรก"); win.geometry("400x500")
        win.attributes('-topmost', True); win.grab_set()
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT telegram_id, username FROM break_logs WHERE id IN (SELECT MAX(id) FROM break_logs GROUP BY telegram_id) AND action_type = 'START'")
        active = cur.fetchall(); conn.close()
        if not active:
            ctk.CTkLabel(win, text="📭 ไม่มีพนักงานค้างสถานะพัก").pack(pady=20)
            return
        for tid, name in active:
            f = ctk.CTkFrame(win); f.pack(fill="x", pady=2, padx=10)
            ctk.CTkLabel(f, text=name).pack(side="left", padx=10)
            ctk.CTkButton(f, text="Clear", width=60, fg_color="#e67e22", 
                           command=lambda t=tid: [manual_clear_ghost_session(t), win.destroy(), self.update_dashboard()]).pack(side="right", padx=5)

    def open_leave_management_window(self):
        win = ctk.CTkToplevel(self); win.title("📅 อนุมัติวันลาพนักงาน"); win.geometry("600x500")
        win.attributes('-topmost', True); win.grab_set()
        f = ctk.CTkScrollableFrame(win, height=400); f.pack(fill="both", expand=True, padx=10, pady=10)
        def refresh():
            for c in f.winfo_children(): c.destroy()
            from database import get_pending_leaves, update_leave_status
            try: pending = get_pending_leaves()
            except: pending = []
            if not pending: ctk.CTkLabel(f, text="📭 ไม่มีรายการลาที่รออนุมัติ").pack(pady=20); return
            for req_id, tid, name, l_type, reason in pending:
                row = ctk.CTkFrame(f); row.pack(fill="x", pady=5, padx=5)
                ctk.CTkLabel(row, text=f"👤 {name}\n📋 {l_type}: {reason}", justify="left").pack(side="left", padx=10, pady=5)
                ctk.CTkButton(row, text="❌ ปฏิเสธ", fg_color="#e74c3c", width=80, command=lambda r=req_id, t=tid: [update_leave_status(r, 'REJECTED'), self.bot.send_message(t, "❌ คำขอลาของคุณถูกปฏิเสธ"), refresh()]).pack(side="right", padx=5)
                ctk.CTkButton(row, text="✅ อนุมัติ", fg_color="#2ecc71", width=80, command=lambda r=req_id, t=tid: [update_leave_status(r, 'APPROVED'), self.bot.send_message(t, "✅ คำขอลาของคุณได้รับการอนุมัติแล้ว"), refresh()]).pack(side="right", padx=5)
        refresh()

    def open_employee_manage_window(self):
        win = ctk.CTkToplevel(self); win.title("👥 จัดการสถานะพนักงาน"); win.geometry("600x600")
        win.attributes('-topmost', True); win.grab_set()
        f = ctk.CTkScrollableFrame(win, height=500); f.pack(fill="both", expand=True, padx=10, pady=10)
        def refresh():
            for c in f.winfo_children(): c.destroy()
            conn = get_connection(); cur = conn.cursor()
            cur.execute("SELECT telegram_id, full_name FROM employees WHERE is_approved = 1")
            active_emps = cur.fetchall(); conn.close()
            for tid, name in active_emps:
                row = ctk.CTkFrame(f); row.pack(fill="x", pady=2, padx=5)
                ctk.CTkLabel(row, text=f"👤 {name}").pack(side="left", padx=10)
                ctk.CTkButton(row, text="🚫 เตะออก", fg_color="#c0392b", width=80, command=lambda t=tid, n=name: self.confirm_kick(t, n, refresh)).pack(side="right", padx=5)
        refresh()

    def confirm_kick(self, tid, name, callback):
        if messagebox.askyesno("ยืนยัน", f"ต้องการเตะคุณ {name} ออกใช่ไหม?"):
            if deactivate_employee_db(tid):
                try: self.bot.send_message(tid, "🚫 <b>สิทธิ์ของคุณถูกระงับ</b>", parse_mode="HTML")
                except: pass
                messagebox.showinfo("สำเร็จ", f"เตะ {name} ออกแล้ว"); callback()

    def open_finance_window(self):
        win = ctk.CTkToplevel(self); win.title("💰 ประวัติการเงิน/ค่าปรับ"); win.geometry("900x700")
        win.attributes('-topmost', True); win.grab_set()
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT e.full_name, s.amount, s.over_minutes, s.timestamp, s.reason FROM salary_deductions s JOIN employees e ON s.telegram_id = e.telegram_id ORDER BY s.id DESC")
        data = cur.fetchall(); conn.close()
        tree = ttk.Treeview(win, columns=("n", "a", "m", "t", "r"), show="headings")
        for c, h in zip(("n", "a", "m", "t", "r"), ("พนักงาน", "ยอดหัก", "นาที", "เวลา", "เหตุผล")):
            tree.heading(c, text=h); tree.column(c, width=120, anchor="center")
        for r in data: tree.insert("", "end", values=r)
        tree.pack(fill="both", expand=True, padx=10, pady=10)

    def open_shift_manage_window(self):
        win = ctk.CTkToplevel(self); win.title("📅 จัดการกะพนักงาน"); win.geometry("500x400")
        win.attributes('-topmost', True); win.grab_set()
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT telegram_id, full_name FROM employees WHERE is_approved = 1")
        emp_list = cur.fetchall()
        cur.execute("SELECT shift_id, shift_name FROM shifts"); shift_list = cur.fetchall(); conn.close()
        ev = ctk.StringVar(value="เลือกพนักงาน..."); ctk.CTkComboBox(win, values=[f"{n} ({t})" for t, n in emp_list], variable=ev, width=300).pack(pady=10)
        sv = ctk.StringVar(value="เลือกกะ..."); ctk.CTkComboBox(win, values=[f"{sn} (ID:{sid})" for sid, sn in shift_list], variable=sv, width=300).pack(pady=10)
        def save():
            tid = ev.get().split('(')[-1].replace(')', ''); sid = sv.get().split('ID:')[-1].replace(')', '')
            if tid.isdigit() and sid.isdigit() and update_employee_shift(int(tid), int(sid)):
                messagebox.showinfo("OK", "ย้ายกะสำเร็จ"); win.destroy()
        ctk.CTkButton(win, text="💾 บันทึกการย้ายกะ", command=save, fg_color="#27ae60").pack(pady=20)

    def open_analytics_window(self):
        win = ctk.CTkToplevel(self); win.title("📊 Analytics & Leaderboard"); win.geometry("950x750")
        win.attributes('-topmost', True); win.grab_set()
        ctk.CTkLabel(win, text="📊 สรุปผลงานพนักงานรายคน", font=("Segoe UI", 16, "bold")).pack(pady=10)
        perf = calculate_performance_scores()
        tree = ttk.Treeview(win, columns=("n", "u", "s", "t"), show="headings", height=8)
        for c, h in zip(("n", "u", "s", "t"), ("พนักงาน", "นาทีที่ใช้", "คะแนน", "สถานะ")):
            tree.heading(c, text=h); tree.column(c, width=150, anchor="center")
        for item in perf: tree.insert("", "end", values=item)
        tree.pack(fill="x", padx=20, pady=5)
        ctk.CTkLabel(win, text="🏆 พนักงานวินัยเหล็ก (Streak สูงสุด)", font=("Segoe UI", 16, "bold"), text_color="#f1c40f").pack(pady=(20, 5))
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT e.full_name, s.streak_count FROM discipline_streaks s JOIN employees e ON s.telegram_id = e.telegram_id WHERE s.streak_count > 0 ORDER BY s.streak_count DESC LIMIT 5")
        top_streaks = cur.fetchall(); conn.close()
        f_leader = ctk.CTkFrame(win, fg_color="#2b2b2b"); f_leader.pack(fill="x", padx=100, pady=10)
        if not top_streaks: ctk.CTkLabel(f_leader, text="ยังไม่มีข้อมูลสะสม Streak").pack(pady=10)
        else:
            for i, (name, count) in enumerate(top_streaks, 1):
                medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else "🎖️"
                ctk.CTkLabel(f_leader, text=f"{medal} {name} — {count} วันต่อเนื่อง", font=("Segoe UI", 13)).pack(pady=2)

    def open_evaluation_window(self):
        eval_win = ctk.CTkToplevel(self); eval_win.title("⭐ ประเมินพนักงาน (20 หัวข้อ)"); eval_win.geometry("650x950")
        eval_win.attributes('-topmost', True); eval_win.grab_set()
        ctk.CTkButton(eval_win, text="📜 ดูประวัติประเมินย้อนหลัง", command=self.show_kpi_history).pack(pady=5)
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT telegram_id, full_name FROM employees WHERE is_approved = 1")
        emp_list = cur.fetchall(); conn.close()
        emp_var = ctk.StringVar(value="เลือกพนักงาน...")
        ctk.CTkComboBox(eval_win, values=[f"{n} ({t})" for t, n in emp_list], variable=emp_var, width=400).pack(pady=10)
        frame_scores = ctk.CTkScrollableFrame(eval_win, height=600); frame_scores.pack(fill="both", padx=30, pady=10)
        kpi_titles = ["1. ปริมาณงาน", "2. คุณภาพงาน", "3. ขั้นตอนงาน", "4. ความคิดสร้างสรรค์", "5. ความกระตือรือร้น", "6. จิตบริการ", "7. การแก้ปัญหา", "8. ทีมเวิร์ค", "9. วินัยพื้นฐาน", "10. ความเร็วตอบ", "11. ความถูกต้อง", "12. การสื่อสาร", "13. การขาย", "14. รับมือปัญหา", "15. ตรงเวลากะ", "16. ความเป็นมืออาชีพ", "17. การส่งต่อเคส", "18. พึงพอใจลูกค้า", "19. ความซื่อสัตย์"]
        score_entries = []
        for text in kpi_titles:
            f = ctk.CTkFrame(frame_scores, fg_color="transparent"); f.pack(fill="x", pady=2)
            ctk.CTkLabel(f, text=text, font=("Segoe UI", 11)).pack(side="left")
            e = ctk.CTkEntry(f, width=50, justify="center"); e.insert(0, "10"); e.pack(side="right")
            score_entries.append(e)
        f20 = ctk.CTkFrame(frame_scores, fg_color="#34495e"); f20.pack(fill="x", pady=10)
        ctk.CTkLabel(f20, text="20. KPI เฉพาะงาน (Auto)", text_color="#f1c40f").pack(pady=5)
        cmt = ctk.CTkEntry(eval_win, width=450, placeholder_text="ระบุหมายเหตุ..."); cmt.pack(pady=5)
        
        def submit():
            sel = emp_var.get()
            if "(" not in sel: messagebox.showwarning("เตือน", "กรุณาเลือกพนักงาน"); return
            tid_str = sel.split('(')[-1].replace(')', ''); tid = int(tid_str)
            try:
                vals = [int(e.get() if e.get().isdigit() else 0) for e in score_entries]
                avg_score = round(sum(vals) / len(vals))
                full_vals = vals + [avg_score]; final_score_net = round(sum(full_vals) / 2)
                comment = cmt.get()
                data = {"telegram_id": tid, "period": datetime.now().strftime('%Y-%m'), "admin_comment": comment, "final_score": final_score_net, "evaluator_id": self.current_admin_id}
                for i, v in enumerate(full_vals, 1): data[f"kpi_{i}"] = v
                if submit_kpi_v3(data):
                    score_msg = (f"📊 <b>ประกาศผลการประเมินงาน (V3)</b>\n━━━━━━━━━━━━━━\n📅 รอบเดือน: {data['period']}\n⭐ คะแนนสุทธิ: <b>{final_score_net} / 100</b>\n📝 หมายเหตุ: {comment if comment else '-'}\n\n💡 <i>คะแนนนี้มีผลต่อโบนัสและวินัย</i>")
                    try: self.bot.send_message(tid, score_msg, parse_mode="HTML")
                    except Exception as e: print(f"Bot send error: {e}")
                    messagebox.showinfo("สำเร็จ", f"บันทึกและส่งผลเรียบร้อย!\nคะแนน: {final_score_net}/100"); eval_win.destroy()
            except Exception as e: messagebox.showerror("Error", f"ผิดพลาด: {e}")
        ctk.CTkButton(eval_win, text="💾 บันทึกการประเมิน", height=45, fg_color="#27ae60", command=submit).pack(pady=10)

    def show_kpi_history(self):
        win = ctk.CTkToplevel(self); win.title("📜 ประวัติการประเมิน V3"); win.geometry("800x600")
        win.attributes('-topmost', True); win.grab_set()
        tree = ttk.Treeview(win, columns=("p", "n", "s", "c"), show="headings")
        tree.heading("p", text="รอบเดือน"); tree.heading("n", text="พนักงาน"); tree.heading("s", text="คะแนนสุทธิ"); tree.heading("c", text="หมายเหตุ")
        tree.pack(fill="both", expand=True, padx=10, pady=10)
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT k.period, e.full_name, k.final_score, k.admin_comment FROM admin_kpi_evaluations_v3 k JOIN employees e ON k.telegram_id = e.telegram_id ORDER BY k.period DESC")
        for row in cur.fetchall(): tree.insert("", "end", values=row)
        conn.close()

    def open_settings_window(self):
        win = ctk.CTkToplevel(self); win.title("⚙️ System Settings"); win.geometry("450x850")
        win.attributes('-topmost', True); win.grab_set()
        container = ctk.CTkScrollableFrame(win, width=400, height=750); container.pack(fill="both", expand=True, padx=10, pady=10)
        ctk.CTkLabel(container, text="⏳ โควตาพักต่อวัน (นาที):", font=("Segoe UI", 13, "bold")).pack(pady=(10, 0))
        q_ent = ctk.CTkEntry(container, width=300); q_ent.insert(0, get_setting('daily_quota', '120')); q_ent.pack(pady=5)
        ctk.CTkLabel(container, text="👥 จำกัดคนพักพร้อมกัน (คน):", font=("Segoe UI", 13, "bold")).pack(pady=(10, 0))
        limit_ent = ctk.CTkEntry(container, width=300); limit_ent.insert(0, get_setting('max_break_limit', '5')); limit_ent.pack(pady=5)
        ctk.CTkLabel(container, text="🦷 โควตาทำฟัน (นาที/ครั้ง):", font=("Segoe UI", 13, "bold")).pack(pady=(10, 0))
        dental_ent = ctk.CTkEntry(container, width=300); dental_ent.insert(0, get_setting('quota_dental', '60')); dental_ent.pack(pady=5)
        ctk.CTkLabel(container, text="🏥 โควตาหาหมอ (นาที/ครั้ง):", font=("Segoe UI", 13, "bold")).pack(pady=(10, 0))
        doctor_ent = ctk.CTkEntry(container, width=300); doctor_ent.insert(0, get_setting('quota_doctor', '180')); doctor_ent.pack(pady=5)
        ctk.CTkLabel(container, text="🌐 IP ออฟฟิศที่อนุญาต:", font=("Segoe UI", 13, "bold")).pack(pady=(10, 0))
        ip_ent = ctk.CTkEntry(container, width=300); ip_ent.insert(0, get_setting('office_ip', '')); ip_ent.pack(pady=5)
        ctk.CTkLabel(container, text="📍 พิกัดออฟฟิศ (Lat, Lon):", font=("Segoe UI", 13, "bold")).pack(pady=(10, 0))
        loc_frame = ctk.CTkFrame(container, fg_color="transparent"); loc_frame.pack(fill="x", padx=40)
        lat_ent = ctk.CTkEntry(loc_frame, width=145); lat_ent.insert(0, get_setting('office_lat', '13.75')); lat_ent.pack(side="left", padx=2)
        lon_ent = ctk.CTkEntry(loc_frame, width=145); lon_ent.insert(0, get_setting('office_lon', '100.50')); lon_ent.pack(side="left", padx=2)
        def save():
            set_setting('daily_quota', q_ent.get()); set_setting('max_break_limit', limit_ent.get())
            set_setting('quota_dental', dental_ent.get()); set_setting('quota_doctor', doctor_ent.get())
            set_setting('office_ip', ip_ent.get()); set_setting('office_lat', lat_ent.get()); set_setting('office_lon', lon_ent.get())
            messagebox.showinfo("สำเร็จ", "✅ บันทึกข้อมูลเรียบร้อย"); win.destroy()
        ctk.CTkButton(container, text="💾 บันทึกการตั้งค่าทั้งหมด", command=save, height=45, fg_color="#1f538d").pack(pady=30)

    def apply_rbac_permissions(self):
        if self.current_role != "SUPER":
            for btn in [self.settings_btn, self.admin_manage_btn, self.emp_manage_btn, self.leave_btn, self.finance_btn, self.shift_btn, self.approve_btn]:
                btn.configure(state="disabled", fg_color="gray")

    def open_admin_management(self):
        win = ctk.CTkToplevel(self); win.title("👥 จัดการสิทธิ์"); win.geometry("500x500")
        win.attributes('-topmost', True); win.grab_set()
        id_ent = ctk.CTkEntry(win, placeholder_text="ID Telegram"); id_ent.pack(pady=10)
        name_ent = ctk.CTkEntry(win, placeholder_text="ชื่อ Admin"); name_ent.pack(pady=5)
        def add():
            if id_ent.get().isdigit() and add_new_admin(int(id_ent.get()), name_ent.get()): messagebox.showinfo("OK", "สำเร็จ"); ref()
        ctk.CTkButton(win, text="➕ เพิ่ม Admin", command=add).pack(pady=10)
        f = ctk.CTkScrollableFrame(win, height=300); f.pack(fill="both", expand=True, padx=10, pady=10)
        def ref():
            for c in f.winfo_children(): c.destroy()
            for tid, n, r in get_admin_list():
                row = ctk.CTkFrame(f); row.pack(fill="x", pady=2)
                ctk.CTkLabel(row, text=f"{n} ({r})").pack(side="left", padx=5)
                if r != 'SUPER': ctk.CTkButton(row, text="ลบ", fg_color="red", width=50, command=lambda t=tid: [remove_admin(t), ref()]).pack(side="right", padx=5)
        ref()

    def open_broadcast_window(self):
        msg = ctk.CTkInputDialog(text="ข้อความประกาศ:", title="📢 Broadcast").get_input()
        if msg:
            for tid in get_all_employee_tids():
                try: self.bot.send_message(tid, f"📢 **ประกาศจากแอดมิน**\n\n{msg}")
                except: continue
            messagebox.showinfo("OK", "ส่งข้อความแล้ว")

    def open_approval_management_window(self):
        win = ctk.CTkToplevel(self); win.title("✅ พนักงานใหม่"); win.geometry("600x500")
        win.attributes('-topmost', True); win.grab_set()
        f = ctk.CTkScrollableFrame(win, height=400); f.pack(fill="both", expand=True, padx=10, pady=10)
        def refresh_list():
            for c in f.winfo_children(): c.destroy()
            pending = get_pending_approvals_list()
            for tid, name, sid in pending:
                row = ctk.CTkFrame(f); row.pack(fill="x", pady=5, padx=5)
                ctk.CTkLabel(row, text=f"👤 {name} (ID: {tid})").pack(side="left", padx=10)
                ctk.CTkButton(row, text="✅ อนุมัติ", fg_color="green", width=80, command=lambda t=tid: [approve_member_db(t), refresh_list(), self.update_dashboard()]).pack(side="right", padx=5)
                ctk.CTkButton(row, text="❌ ปฏิเสธ", fg_color="red", width=80, command=lambda t=tid: [deny_member_db(t), refresh_list(), self.update_dashboard()]).pack(side="right", padx=5)
        refresh_list()

    def export_to_csv(self):
        path = filedialog.asksaveasfilename(defaultextension=".csv")
        if path:
            logs = fetch_logs(self.search_var.get(), self.filter_var.get())
            with open(path, 'w', newline='', encoding='utf-8-sig') as f: csv.writer(f).writerows(logs)
            messagebox.showinfo("OK", "Export สำเร็จ")

    def on_closing(self):
        if self.update_task: self.after_cancel(self.update_task)
        self.quit(); self.destroy()

if __name__ == "__main__":
    from bot_service import bot, setup_bot, setup_scheduler

    def start_app(admin_id, role):
        # 1. รัน Backend
        setup_bot()
        setup_scheduler(bot)
        # 2. รัน Dashboard
        app = AppDashboard(admin_id, role, bot)
        app.mainloop()

    login = LoginWindow(on_success=start_app)
    login.mainloop()
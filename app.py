"""日常管家 2.0：卡片式桌面界面。"""
import copy
from datetime import datetime
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import customtkinter as ctk
from core import DEFAULT, Engine, export_errors, save_json
from icons import draw_icon, brand
from settings_panel import SettingsPanel
from update_ui import UpdateUI
from app_paths import prepare_data, VERSION, DATA_DIR

HOME = DATA_DIR
ASSETS = Path(getattr(sys, '_MEIPASS', str(Path(__file__).parent))) / 'assets'
BG, WHITE, INK, MUTED = '#F7F9F6', '#FFFFFF', '#1D3029', '#64736B'
ACCENT, SOFT, LINE, SIDEBAR = '#0C7165', '#E7F3ED', '#E2E8E2', '#F0F3EF'
TASKS = {
    '原神日常': ('原神', 'BetterGI', 'spark', '#A37524', '#FAF2E2'),
    '星铁日常': ('星穹铁道', '三月七小助手', 'rail', '#7957A1', '#F2ECF9'),
    '绝区零日常': ('绝区零', '一条龙助手', 'zenless', '#406BAA', '#EBF1FB'),
    '原神锄大地': ('锄大地', 'BetterGI · 长任务', 'leaf', ACCENT, SOFT),
}


def font(size=13, bold=False):
    return ctk.CTkFont(family='Microsoft YaHei UI', size=size, weight='bold' if bold else 'normal')


class App(SettingsPanel, UpdateUI):
    def __init__(self, root):
        self.root = root
        self.home = HOME
        self.events = queue.Queue()
        self.worker = self.engine = None
        self.current_folder = None
        self.started_at = None
        self.logs = []
        self.config = copy.deepcopy(DEFAULT)
        self.states = {}
        self.images = []
        self.active_page = 'overview'
        settings = HOME / 'settings.json'
        if settings.exists():
            try:
                self.config.update(json.loads(settings.read_text(encoding='utf-8')))
            except (ValueError, OSError) as exc:
                messagebox.showerror('配置读取失败', f'{exc}\n请核对设置后重新保存。')
        root.title('日常管家 · Daily Manager')
        root.geometry('1260x860')
        root.minsize(1080, 740)
        root.configure(fg_color=BG)
        try:
            root.iconbitmap(str(ASSETS / 'app.ico'))
        except tk.TclError:
            pass
        root.grid_columnconfigure(1, weight=1)
        root.grid_rowconfigure(0, weight=1)
        self.build_sidebar()
        self.body = ctk.CTkFrame(root, fg_color=BG, corner_radius=0)
        self.body.grid(row=0, column=1, sticky='nsew', padx=28, pady=(22, 20))
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(1, weight=1)
        top = ctk.CTkFrame(self.body, fg_color='transparent')
        top.grid(row=0, column=0, sticky='ew', pady=(0, 20))
        self.breadcrumb = self.label(top, '工作空间  /  执行总览', 12, MUTED)
        self.breadcrumb.pack(side='left')
        self.label(top, datetime.now().strftime('%Y.%m.%d'), 12, MUTED).pack(side='right')
        self.pages = {}
        for name in ['overview', 'settings', 'history']:
            page = ctk.CTkFrame(self.body, fg_color='transparent')
            page.grid(row=1, column=0, sticky='nsew')
            self.pages[name] = page
        self.build_overview(self.pages['overview'])
        self.build_settings(self.pages['settings'])
        self.build_history(self.pages['history'])
        self.refresh_tasks()
        self.refresh_history()
        self.show_page('overview')
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.after(100, self.pump)
        root.after(1000, self.tick)

    def image(self, name, color=MUTED, size=20):
        image = ctk.CTkImage(draw_icon(name, color, size*2), size=(size, size))
        self.images.append(image)
        return image

    def label(self, parent, text, size=13, color=INK, bold=False, **kw):
        return ctk.CTkLabel(parent, text=text, text_color=color, font=font(size, bold), **kw)

    def card(self, parent, **kw):
        return ctk.CTkFrame(parent, fg_color=WHITE, border_width=1, border_color=LINE, corner_radius=16, **kw)

    def button(self, parent, text, command, icon=None, primary=False, **kw):
        height = kw.pop('height', 40)
        return ctk.CTkButton(parent, text=text, command=command, height=height,
            corner_radius=10, font=font(13, primary), fg_color=ACCENT if primary else WHITE,
            hover_color='#095B51' if primary else '#EEF3ED', text_color=WHITE if primary else INK,
            border_width=0 if primary else 1, border_color=LINE,
            image=self.image(icon, WHITE if primary else MUTED, 17) if icon else None,
            compound='left', **kw)

    def build_sidebar(self):
        side = ctk.CTkFrame(self.root, width=212, corner_radius=0, fg_color=SIDEBAR)
        side.grid(row=0, column=0, sticky='ns')
        side.grid_propagate(False)
        side.grid_rowconfigure(4, weight=1)
        logo = ctk.CTkFrame(side, fg_color='transparent')
        logo.grid(row=0, column=0, sticky='ew', padx=22, pady=(30, 32))
        mark = ctk.CTkImage(brand(128), size=(38, 38))
        self.images.append(mark)
        self.label(logo, '', image=mark).pack(side='left', padx=(0, 10))
        title = ctk.CTkFrame(logo, fg_color='transparent')
        title.pack(side='left')
        self.label(title, '日常管家', 19, bold=True).pack(anchor='w')
        self.label(title, 'DAILY MANAGER', 9, MUTED).pack(anchor='w')
        self.label(side, '工作空间', 11, MUTED).grid(row=1, column=0, sticky='w', padx=24, pady=(0, 10))
        nav = ctk.CTkFrame(side, fg_color='transparent')
        nav.grid(row=2, column=0, sticky='ew', padx=12)
        self.nav_buttons = {}
        for name, title, icon in [('overview', '执行总览', 'overview'), ('settings', '任务设置', 'settings'), ('history', '历史与日志', 'history')]:
            btn = ctk.CTkButton(nav, text=title, image=self.image(icon), command=lambda n=name: self.show_page(n),
                anchor='w', compound='left', height=46, corner_radius=10, width=188,
                fg_color='transparent', hover_color='#E1E9E0', text_color=MUTED, font=font(14))
            btn.pack(fill='x', pady=3)
            self.nav_buttons[name] = btn
        footer = ctk.CTkFrame(side, fg_color='transparent')
        footer.grid(row=5, column=0, sticky='ew', padx=22, pady=24)
        self.label(footer, '本地执行 · 日志留在本机', 11, MUTED).pack(anchor='w')
        self.label(footer, 'Version ' + VERSION, 11, MUTED).pack(anchor='w', pady=(6, 0))
        self.button(footer, '软件更新', self.update_dialog, 'download', width=164).pack(pady=(12, 0))

    def title_row(self, page, title, subtitle):
        row = ctk.CTkFrame(page, fg_color='transparent')
        row.pack(fill='x', pady=(0, 19))
        words = ctk.CTkFrame(row, fg_color='transparent')
        words.pack(side='left')
        self.label(words, title, 28, bold=True).pack(anchor='w')
        self.label(words, subtitle, 12, MUTED).pack(anchor='w', pady=(5, 0))
        return row

    def build_overview(self, page):
        heading = self.title_row(page, '把日常，交给管家。', '依次完成三个世界的日常，再为长任务留出时间。')
        self.button(heading, '运行前检查', self.preflight, 'shield', width=128).pack(side='right', pady=6)
        self.hero = self.card(page)
        self.hero.pack(fill='x', pady=(0, 18))
        hero_top = ctk.CTkFrame(self.hero, fg_color='transparent')
        hero_top.pack(fill='x', padx=22, pady=(20, 14))
        left = ctk.CTkFrame(hero_top, fg_color='transparent')
        left.pack(side='left', fill='x', expand=True)
        self.hero_tag = self.label(left, '准备就绪', 11, ACCENT, True, fg_color=SOFT, corner_radius=6, width=78, height=25)
        self.hero_tag.pack(anchor='w')
        self.hero_title = self.label(left, '今天的旅程，从这里开始', 20, bold=True)
        self.hero_title.pack(anchor='w', pady=(9, 3))
        self.hero_desc = self.label(left, '选择任务并检查方案，点击开始即可串行执行。', 12, MUTED)
        self.hero_desc.pack(anchor='w')
        actions = ctk.CTkFrame(hero_top, fg_color='transparent')
        actions.pack(side='right', padx=(12, 0))
        self.start_btn = self.button(actions, '开始本轮', self.start, 'play', True, width=145, height=44)
        self.start_btn.pack(pady=(0, 8))
        self.test_btn = self.button(actions, '模拟执行', lambda: self.start(True), 'monitor', width=145)
        self.test_btn.pack()
        self.progress = ctk.CTkProgressBar(self.hero, height=5, corner_radius=0, progress_color=ACCENT, fg_color='#EDF2EC')
        self.progress.pack(fill='x', padx=22, pady=(0, 12))
        self.progress.set(0)
        metrics = ctk.CTkFrame(self.hero, fg_color='transparent')
        metrics.pack(fill='x', padx=22, pady=(0, 16))
        self.progress_text = self.label(metrics, '0 / 4 项已完成', 12, MUTED)
        self.progress_text.pack(side='left')
        self.elapsed = self.label(metrics, '尚未开始', 12, MUTED)
        self.elapsed.pack(side='right')
        panel = ctk.CTkFrame(page, fg_color='transparent')
        panel.pack(fill='x', pady=(0, 18))
        panel.grid_columnconfigure(0, weight=1)
        panel.grid_columnconfigure(1, weight=0)
        self.queue_panel = self.card(panel)
        self.queue_panel.grid(row=0, column=0, sticky='nsew', padx=(0, 16))
        qhead = ctk.CTkFrame(self.queue_panel, fg_color='transparent')
        qhead.pack(fill='x', padx=19, pady=(15, 5))
        self.label(qhead, '执行队列', 15, bold=True).pack(side='left')
        self.label(qhead, '按顺序执行', 11, MUTED).pack(side='right')
        self.queue_rows = ctk.CTkFrame(self.queue_panel, fg_color='transparent')
        self.queue_rows.pack(fill='x', padx=12, pady=(0, 10))
        self.task_widgets = {}
        policy = self.card(panel, width=240)
        policy.grid(row=0, column=1, sticky='nsew')
        self.label(policy, '放心交给它', 15, bold=True).pack(anchor='w', padx=20, pady=(17, 14))
        for title, sub, icon in [('串行运行', '同一时间只执行一个任务', 'queue'), ('完成即关闭', '释放游戏与助手占用', 'check'), ('三次失败后回退', '分身失败 3 次，改用主桌面', 'monitor')]:
            item = ctk.CTkFrame(policy, fg_color='transparent')
            item.pack(fill='x', padx=20, pady=(0, 13))
            self.label(item, '', image=self.image(icon, ACCENT, 19)).pack(side='left', padx=(0, 10))
            text = ctk.CTkFrame(item, fg_color='transparent')
            text.pack(side='left')
            self.label(text, title, 12, bold=True).pack(anchor='w')
            self.label(text, sub, 11, MUTED).pack(anchor='w', pady=(2, 0))
        self.stop_btn = self.button(policy, '停止并清理', self.stop, 'stop', width=198)
        self.stop_btn.pack(padx=20, pady=(2, 16))
        self.stop_btn.configure(state='disabled')
        logs = self.card(page)
        logs.pack(fill='both', expand=True)
        lhead = ctk.CTkFrame(logs, fg_color='transparent')
        lhead.pack(fill='x', padx=18, pady=(12, 8))
        self.label(lhead, '运行记录', 15, bold=True).pack(side='left')
        self.log_filter = ctk.CTkSegmentedButton(lhead, values=['全部', '错误', '警告'], command=lambda _: self.render_logs(),
            height=29, font=font(11), fg_color='#F0F3EF', selected_color='#DCECE0',
            selected_hover_color='#D0E5D6', unselected_color='#F0F3EF', text_color=INK,
            unselected_hover_color='#E3EBE1', text_color_disabled=MUTED)
        self.log_filter.set('全部')
        self.log_filter.pack(side='right')
        self.output = ctk.CTkTextbox(logs, fg_color='#FCFDFB', text_color=MUTED, font=('Consolas', 11),
                                    corner_radius=9, height=100, wrap='word', border_width=0)
        self.output.pack(fill='both', expand=True, padx=12, pady=(0, 12))
        self.output.insert('end', '运行日志会显示在这里。你可以先进行一次模拟执行，确认任务顺序。\n')
        self.output.configure(state='disabled')
        self.output.tag_config('error', foreground='#B13F3F')
        self.output.tag_config('warning', foreground='#926112')

    def build_history(self, page):
        heading = self.title_row(page, '每次执行，都有迹可循', '查看结果，或把错误与前后文一起打包。')
        self.button(heading, '刷新记录', self.refresh_history, 'refresh', width=120).pack(side='right')
        history_card = self.card(page)
        history_card.pack(fill='both', expand=True, pady=(0, 16))
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('History.Treeview', rowheight=47, background=WHITE, fieldbackground=WHITE, foreground=INK,
                         font=('Microsoft YaHei UI', 10), borderwidth=0, relief='flat')
        style.configure('History.Treeview.Heading', background='#F1F5EF', foreground=MUTED,
                         font=('Microsoft YaHei UI', 10), padding=12, relief='flat')
        style.map('History.Treeview', background=[('selected', SOFT)], foreground=[('selected', ACCENT)])
        frame = tk.Frame(history_card, bg=WHITE)
        frame.pack(fill='both', expand=True, padx=15, pady=15)
        self.history = ttk.Treeview(frame, columns=('time', 'status', 'mode', 'count'), show='headings', style='History.Treeview', selectmode='browse', height=6)
        for key, text, width in [('time', '运行批次', 240), ('status', '执行结果', 160), ('mode', '长任务方式', 150), ('count', '任务数', 70)]:
            self.history.heading(key, text=text)
            self.history.column(key, width=width, minwidth=70, stretch=key == 'time')
        scroll = ttk.Scrollbar(frame, command=self.history.yview)
        scroll.pack(side='right', fill='y')
        self.history.pack(side='left', fill='both', expand=True)
        self.history.configure(yscrollcommand=scroll.set)
        self.empty_history = self.label(history_card, '还没有执行记录，先去总览进行一次模拟执行吧。', 13, MUTED)
        actions = ctk.CTkFrame(page, fg_color='transparent')
        actions.pack(fill='x', pady=(0, 14))
        self.button(actions, '打开日志文件夹', self.open_logs, 'folder', width=170).pack(side='left')
        self.button(actions, '导出错误诊断包', self.export, 'download', True, width=175).pack(side='right')
        note = self.card(page)
        note.pack(fill='x')
        self.label(note, '日志各自归档，分析更轻松', 13, bold=True).pack(anchor='w', padx=20, pady=(14, 5))
        self.label(note, 'normal.log  正常记录     errors.log  错误与堆栈     warnings.log  警告\n'
                   '诊断包包含错误前后文和每次重试结果。分身失败的日志会保留，即使最终回退成功。',
                   11, MUTED, justify='left').pack(anchor='w', padx=20, pady=(0, 15))

    def show_page(self, name):
        self.active_page = name
        for key, page in self.pages.items():
            if key == name:
                page.tkraise()
            self.nav_buttons[key].configure(fg_color='#DFEADF' if key == name else 'transparent',
                                            text_color=ACCENT if key == name else MUTED)
        self.breadcrumb.configure(text='工作空间  /  ' + {'overview': '执行总览', 'settings': '任务设置', 'history': '历史与日志'}[name])

    def refresh_tasks(self):
        for row in self.queue_rows.winfo_children():
            row.destroy()
        self.task_widgets.clear()
        names = self.config['order'] + ['原神锄大地']
        for i, name in enumerate(names):
            title, sub, icon, color, soft = TASKS[name]
            row = ctk.CTkFrame(self.queue_rows, fg_color='transparent', height=49)
            row.pack(fill='x', pady=3)
            self.label(row, f'{i+1:02d}', 11, MUTED, width=25).pack(side='left', padx=(0, 8))
            self.label(row, '', image=self.image(icon, color, 21), width=36, height=36, fg_color=soft, corner_radius=10).pack(side='left', padx=(0, 12))
            words = ctk.CTkFrame(row, fg_color='transparent')
            words.pack(side='left')
            self.label(words, '原神 · 锄大地' if name == '原神锄大地' else title + ' · 日常', 12, bold=True).pack(anchor='w')
            self.label(words, sub, 11, MUTED).pack(anchor='w')
            status = self.label(row, '', 11, MUTED, fg_color='#F1F4EF', corner_radius=6, width=96, height=26)
            status.pack(side='right', padx=6)
            self.task_widgets[name] = status
            self.set_task(name, self.states.get(name, '等待执行') if name in self.config['enabled'] else '未选择')
        self.update_progress()

    def set_task(self, name, text):
        self.states[name] = text
        color, back = MUTED, '#F1F4EF'
        if text == '已完成':
            color, back = ACCENT, SOFT
        elif text in ('失败', '已停止'):
            color, back = '#B13F3F', '#FBECEC'
        elif any(word in text for word in ('执行中', '尝试', '登录', '回退')):
            color, back = '#926112', '#FAF1DF'
        if name in self.task_widgets:
            self.task_widgets[name].configure(text=text, text_color=color, fg_color=back)
        self.update_progress()

    def update_progress(self):
        if not hasattr(self, 'progress'):
            return
        total = len(self.config['enabled'])
        done = sum(self.states.get(n) == '已完成' for n in self.config['enabled'])
        self.progress.set(done/max(total, 1))
        self.progress_text.configure(text=f'{done} / {total} 项已完成')

    def read_config(self):
        config = copy.deepcopy(self.config)
        for key, var in self.vars.items():
            config[key] = var.get().strip()
        for key in ['daily_timeout', 'long_timeout', 'twin_timeout']:
            config[key] = int(config[key])
            if config[key] <= 0:
                raise ValueError('超时时间必须大于 0')
        config['order'] = list(self.order_names)
        config['enabled'] = [name for name, var in self.enabled_vars.items() if var.get()]
        return config

    def running(self):
        return bool(self.worker and self.worker.is_alive())

    def save(self):
        if self.running():
            messagebox.showinfo('运行中', '请停止本轮后再保存设置。')
            return False
        try:
            self.config = self.read_config()
            save_json(HOME / 'settings.json', self.config)
            self.refresh_tasks()
            self.hero_desc.configure(text='设置已保存，下次执行将使用新的任务方案。')
            return True
        except (ValueError, OSError) as exc:
            messagebox.showerror('无法保存', str(exc))
            return False

    def preflight(self):
        if self.running():
            return
        try:
            issues = Engine(self.read_config(), HOME).check()
            if issues:
                messagebox.showwarning('运行前需要处理', '\n\n'.join(issues))
            else:
                messagebox.showinfo('检查通过', '路径和方案检查通过。首次真实执行请观察完整流程。')
        except Exception as exc:
            messagebox.showerror('检查失败', str(exc))

    def start(self, simulate=False):
        if self.running() or not self.save():
            return
        self.states.clear()
        self.refresh_tasks()
        self.logs.clear()
        self.render_logs()
        self.started_at = time.monotonic()
        self.start_btn.configure(state='disabled')
        self.test_btn.configure(state='disabled')
        self.stop_btn.configure(state='normal')
        self.hero_tag.configure(text='模拟执行' if simulate else '执行中')
        self.hero_title.configure(text='正在验证你的任务队列' if simulate else '管家正在处理今天的日常')
        self.hero_desc.configure(text='不会启动游戏，也不会修改助手配置。' if simulate else '日常期间请勿操作游戏；长任务回退时会使用主桌面。')
        self.show_page('overview')
        self.engine = Engine(self.config, HOME, lambda kind, value: self.events.put((kind, value)), simulate)
        self.worker = threading.Thread(target=self.engine.run, daemon=False)
        self.worker.start()
        if not simulate:
            self.root.iconify()

    def stop(self):
        if self.engine:
            self.engine.stop.set()
            self.hero_tag.configure(text='正在停止')
            self.hero_title.configure(text='正在结束任务并清理进程')
            self.hero_desc.configure(text='请等待清理完成，停止不会触发主桌面回退。')

    def render_logs(self):
        if not hasattr(self, 'output'):
            return
        self.output.configure(state='normal')
        self.output.delete('1.0', 'end')
        mode = self.log_filter.get()
        for line in self.logs[-2000:]:
            if mode == '错误' and '[ERROR]' not in line:
                continue
            if mode == '警告' and '[WARNING]' not in line:
                continue
            self.output.insert('end', line, 'error' if '[ERROR]' in line else 'warning' if '[WARNING]' in line else '')
        self.output.see('end')
        self.output.configure(state='disabled')

    def pump(self):
        changed = False
        for _ in range(250):
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == 'log':
                self.logs.append(value)
                self.logs = self.logs[-2500:]
                changed = True
            elif kind.startswith('update_'):
                self.update_event(kind, value)
            elif kind == 'scan_done':
                self.on_scan_done(value)
            elif kind == 'scan_failed':
                self.scanning = False
                self.scan_button.configure(state='normal', text='重新扫描')
                self.scan_note.configure(text='扫描未完成：' + value)
            elif kind == 'folder':
                self.current_folder = Path(value)
            elif kind == 'task':
                name, state = value
                self.set_task(name, state)
                if '回退' in state:
                    self.hero_tag.configure(text='已回退')
                    self.hero_title.configure(text='分身失败，正在使用主桌面执行')
                    self.hero_desc.configure(text='同一个锄大地任务正在主桌面运行，会占用键盘和鼠标。')
            elif kind == 'done':
                success = value['status'] == 'success'
                self.hero_tag.configure(text='模拟完成' if value['simulation'] and success else '本轮完成' if success else '需要查看')
                self.hero_title.configure(text='今天的任务已完成' if success else '任务已停止' if value['status'] == 'cancelled' else '这次执行遇到了一点问题')
                message = '模拟验证通过，真实运行前请填写方案名称。' if value['simulation'] else '日志已归档，可以在历史页面查看。'
                if value.get('long_execution_mode') == 'main_desktop' and success:
                    message = '长任务已通过主桌面完成；3 次分身失败记录已保留。'
                self.hero_desc.configure(text=message)
                self.start_btn.configure(state='normal')
                self.test_btn.configure(state='normal')
                self.stop_btn.configure(state='disabled')
                self.refresh_history()
        if changed:
            self.render_logs()
        self.root.after(150, self.pump)

    def tick(self):
        if self.started_at is not None:
            if self.running():
                seconds = int(time.monotonic()-self.started_at)
                self.elapsed.configure(text=f'已用时  {seconds//3600:02d}:{seconds//60%60:02d}:{seconds%60:02d}')
        self.root.after(1000, self.tick)

    def refresh_history(self):
        for item in self.history.get_children():
            self.history.delete(item)
        for file in sorted((HOME / 'runs').glob('*/summary.json'), reverse=True):
            try:
                data = json.loads(file.read_text(encoding='utf-8'))
                status = {'success': '已完成', 'failed': '失败', 'cancelled': '已停止', 'running': '未完成 / 中断'}.get(data['status'], data['status'])
                if data.get('simulation'):
                    status = '模拟 · ' + status
                mode = {'desktop_twin': '桌面分身', 'main_desktop': '主桌面回退'}.get(data.get('long_execution_mode'), '—')
                self.history.insert('', 'end', iid=str(file.parent), values=(file.parent.name, status, mode, len(data['tasks'])))
            except (OSError, ValueError, KeyError):
                continue
        if self.history.get_children():
            self.empty_history.place_forget()
        else:
            self.empty_history.place(relx=.5, rely=.45, anchor='center')

    def selected_folder(self):
        selected = self.history.selection()
        return Path(selected[0]) if selected else self.current_folder

    def open_logs(self):
        folder = self.selected_folder() or HOME / 'runs'
        folder.mkdir(exist_ok=True)
        os.startfile(str(folder))

    def export(self):
        if self.running():
            messagebox.showinfo('运行中', '等待本轮结束后再导出，确保包含完整日志。')
            return
        folder = self.selected_folder()
        if not folder:
            messagebox.showinfo('暂无日志', '先执行一轮或模拟执行。')
            return
        try:
            path = export_errors(folder)
            messagebox.showinfo('诊断包已导出', f'{path}\n\n发送前请检查个人信息。')
            subprocess.Popen(['explorer.exe', '/select,', str(path)])
        except Exception as exc:
            messagebox.showerror('导出失败', str(exc))

    def close(self):
        if self.running():
            if messagebox.askyesno('任务仍在运行', '停止并清理本轮游戏和助手后关闭？'):
                self.stop()
                self.root.after(500, self.close_when_done)
            return
        self.root.destroy()

    def close_when_done(self):
        if self.running():
            self.root.after(500, self.close_when_done)
        else:
            self.root.destroy()


def main():
    import msvcrt
    prepare_data()
    lock_dir = Path(os.environ.get('LOCALAPPDATA', str(HOME))) / 'DailyGameManager'
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock = (lock_dir / 'manager.lock').open('a+b')
    lock.seek(0)
    if not lock.read(1):
        lock.write(b'0'); lock.flush()
    lock.seek(0)
    try:
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, '日常管家已经打开，请使用现有窗口。', '日常管家', 0x40)
        return
    ctk.set_appearance_mode('light')
    ctk.set_default_color_theme('green')
    root = ctk.CTk()
    app = App(root)
    if '--self-test' in sys.argv:
        root.withdraw()
        app.start(True)
        def finish_test():
            if app.running():
                root.after(100, finish_test)
            else:
                save_json(HOME / 'self-test.json', {'status': app.engine.summary['status'],
                    'task_count': len(app.engine.summary['tasks']), 'mode': 'simulation', 'version': VERSION})
                root.destroy()
        root.after(1500, finish_test)
    if '--self-test' not in sys.argv:
        root.after(1800, lambda: app.check_update(True))
    root.mainloop()
    lock.close()


if __name__ == '__main__':
    main()

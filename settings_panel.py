"""设置页：任务卡片排序、本机发现和助手配置向导。"""
import json
from pathlib import Path
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
import discovery
import setup_profiles

ACCENT, SOFT, INK, MUTED, LINE = '#0C7165', '#E7F3ED', '#1D3029', '#64736B', '#E2E8E2'


def ui_font(size=12, bold=False):
    return ctk.CTkFont(family='Microsoft YaHei UI', size=size, weight='bold' if bold else 'normal')


class SettingsPanel:
    def build_settings(self, page):
        self.scan_report = None
        self.scanning = False
        self.catalog = discovery.bgi_catalog(self.config['bettergi'])
        self.order_names = list(self.config['order'])
        self.vars, self.field_widgets, self.enabled_vars = {}, {}, {}
        heading = self.title_row(page, '安排好日常，也照顾好细节', '识别本机安装、选择已有方案，按你喜欢的顺序开始。')
        self.button(heading, '保存设置', self.save, 'check', True, width=120).pack(side='right')
        scan_card = self.card(page)
        scan_card.pack(fill='x', pady=(0, 16))
        scan_head = ctk.CTkFrame(scan_card, fg_color='transparent')
        scan_head.pack(fill='x', padx=20, pady=(16, 6))
        self.label(scan_head, '', image=self.image('monitor', ACCENT, 23)).pack(side='left', padx=(0, 10))
        self.label(scan_head, '换电脑，也能快速接上', 15, bold=True).pack(side='left')
        self.scan_button = self.button(scan_head, '扫描本机', self.scan_machine, 'refresh', width=115)
        self.scan_button.pack(side='right')
        scan_bottom = ctk.CTkFrame(scan_card, fg_color='transparent')
        scan_bottom.pack(fill='x', padx=20, pady=(0, 15))
        self.scan_note = self.label(scan_bottom, '读取安装位置与已保存的任务；扫描后先预览，再采用。', 12, MUTED)
        self.scan_note.pack(side='left', fill='x', expand=True)
        self.adopt_button = self.button(scan_bottom, '采用识别结果', self.adopt_scan, width=118)
        self.adopt_button.pack(side='right', padx=(8, 0))
        self.adopt_button.configure(state='disabled')
        self.button(scan_bottom, '选择扫描位置', self.scan_folder, 'folder', width=138).pack(side='right')
        self.settings_tabs = ctk.CTkTabview(page, fg_color='transparent', corner_radius=12,
            segmented_button_fg_color='#EDF2EB', segmented_button_selected_color='#D7E8D5',
            segmented_button_selected_hover_color='#C9DEC6', segmented_button_unselected_color='#EDF2EB',
            segmented_button_unselected_hover_color='#DBE7D8', text_color=INK, height=420)
        self.settings_tabs.pack(fill='both', expand=True)
        for title in ['任务与方案', '运行选项', '安装路径']:
            tab = self.settings_tabs.add(title)
            tab.grid_columnconfigure(0, weight=1)
            tab.grid_rowconfigure(0, weight=1)
        pages = {}
        for title in ['任务与方案', '运行选项', '安装路径']:
            content = ctk.CTkScrollableFrame(self.settings_tabs.tab(title), fg_color='transparent', corner_radius=0)
            content.grid(row=0, column=0, sticky='nsew')
            pages[title] = content
        content = pages['任务与方案']
        order_card = self.card(content)
        order_card.pack(fill='x', padx=(0, 7), pady=(0, 15))
        head = ctk.CTkFrame(order_card, fg_color='transparent')
        head.pack(fill='x', padx=20, pady=(17, 9))
        self.label(head, '每天怎么排，由你决定', 15, bold=True).pack(side='left')
        self.label(head, '箭头调序 · 开关选择', 11, MUTED).pack(side='right')
        self.order_container = ctk.CTkFrame(order_card, fg_color='transparent')
        self.order_container.pack(fill='x', padx=14, pady=(0, 12))
        for name in ['原神日常', '星铁日常', '绝区零日常', '原神锄大地']:
            self.enabled_vars[name] = tk.BooleanVar(value=name in self.config['enabled'])
        self.render_order()
        bgi = self.form_card(content, 'BetterGI · 使用你已保存的方案', '一条龙名称来自方案本身，不是脚本名，也不需要输入 .json 后缀。')
        self.field(bgi, 'daily_name', '日常一条龙', '从已保存的一条龙方案中选择')
        self.daily_detail = self.label(bgi, '', 11, MUTED, justify='left', anchor='w', wraplength=720)
        self.daily_detail.pack(fill='x', padx=20, pady=(0, 14))
        self.field(bgi, 'long_kind', '长任务来源', '')
        self.field(bgi, 'long_name', '最后执行的长任务', '从调度器配置组中选择')
        self.long_detail = self.label(bgi, '', 11, MUTED, justify='left', anchor='w', wraplength=720)
        self.long_detail.pack(fill='x', padx=20, pady=(0, 18))
        march = self.form_card(content, '星穹铁道 · 轮流完成日常', '沿用三月七小助手中的刷本目标、账号顺序和登录设置。')
        self.field(march, 'march_account', '执行哪些账号', '')
        self.march_detail = self.label(march, '全部轮流会执行原助手中已勾选参与轮流的账号。', 11, MUTED, anchor='w')
        self.march_detail.pack(fill='x', padx=20, pady=(0, 17))
        zzz = self.form_card(content, '绝区零 · 从基础日常开始', '模板配置邮件、签到、录像店、咖啡与领奖；刷本目标由你另外选择。')
        self.field(zzz, 'zzz_instance', '使用哪个账号', '例如 1；多个账号用英文逗号分隔')
        self.zzz_detail = self.label(zzz, '', 11, MUTED, justify='left', anchor='w', wraplength=730)
        self.zzz_detail.pack(fill='x', padx=20, pady=(0, 12))
        bar = ctk.CTkFrame(zzz, fg_color='transparent')
        bar.pack(fill='x', padx=20, pady=(0, 18))
        self.button(bar, '一键配置基础日常', self.preview_zzz, 'spark', True, width=170).pack(side='left')
        self.button(bar, '还原上次配置', self.restore_zzz, 'history', width=145).pack(side='right')
        options = self.form_card(pages['运行选项'], '时间与容错', '每次尝试单独计时，手动停止不会触发主桌面回退。')
        for key, title, hint in [('daily_timeout', '每项日常超时', '分钟'), ('long_timeout', '每次长任务超时', '分钟'),
                                 ('twin_timeout', '等待分身登录', '分钟')]:
            self.field(options, key, title, hint)
        self.label(options, '分身尝试 1 → 分身尝试 2 → 分身尝试 3 → 主桌面执行\n每次先清理游戏和分身；主桌面回退会占用键鼠。',
                   12, MUTED, justify='left').pack(anchor='w', padx=20, pady=(4, 20))
        paths = self.form_card(pages['安装路径'], '程序与游戏位置', '可从扫描结果选择；找不到时点击“浏览”，也可以添加扫描位置。')
        for key, title in [('bettergi', 'BetterGI'), ('march', '三月七 m7a.exe'), ('zzz', '绝区零一条龙'),
                           ('genshin', '原神游戏'), ('starrail', '星铁游戏'), ('zenless', '绝区零游戏')]:
            self.field(paths, key, title, '', browse=True)
        self.label(paths, '扫描仅检查正在运行的程序、安装记录、常见位置及你选择的目录。',
                   11, MUTED).pack(anchor='w', padx=20, pady=(0, 18))
        self.update_choices()
        self.update_zzz_detail()
        for key in ['daily_name', 'long_name', 'long_kind']:
            self.vars[key].trace_add('write', lambda *_, k=key: self.on_plan_change(k))
        if '--self-test' not in sys.argv and (self.config.get('last_scan_device') != discovery.device_tag() or
                any(not Path(self.config[key]).is_file() for key in discovery.EXECUTABLES)):
            self.root.after(500, lambda: self.scan_machine(auto=True))

    def form_card(self, parent, title, subtitle):
        card = self.card(parent)
        card.pack(fill='x', padx=(0, 7), pady=(0, 15))
        self.label(card, title, 15, bold=True).pack(anchor='w', padx=20, pady=(18, 5))
        self.label(card, subtitle, 12, MUTED, wraplength=740, justify='left').pack(anchor='w', padx=20, pady=(0, 17))
        return card

    def render_order(self):
        for child in self.order_container.winfo_children():
            child.destroy()
        specs = {'原神日常': ('原神', 'BetterGI · 一条龙', 'spark', '#A37524', '#FAF2E2'),
                 '星铁日常': ('星穹铁道', '三月七 · 所选账号日常', 'rail', '#7957A1', '#F2ECF9'),
                 '绝区零日常': ('绝区零', '一条龙 · 基础日常', 'zenless', '#406BAA', '#EBF1FB'),
                 '原神锄大地': ('锄大地长任务', '日常全部成功后执行', 'leaf', ACCENT, SOFT)}
        for index, name in enumerate(self.order_names + ['原神锄大地']):
            title, sub, icon, color, soft = specs[name]
            row = ctk.CTkFrame(self.order_container, fg_color='#F7F9F5', corner_radius=11)
            row.pack(fill='x', pady=4)
            self.label(row, f'{index+1:02d}', 12, MUTED, width=30).pack(side='left', padx=(10, 4), pady=12)
            self.label(row, '', image=self.image(icon, color, 21), width=38, height=38,
                       fg_color=soft, corner_radius=10).pack(side='left', padx=(0, 12))
            text = ctk.CTkFrame(row, fg_color='transparent')
            text.pack(side='left', pady=10)
            self.label(text, title, 13, bold=True).pack(anchor='w')
            self.label(text, sub, 11, MUTED).pack(anchor='w')
            ctk.CTkSwitch(row, text='', variable=self.enabled_vars[name], width=60, switch_width=43,
                switch_height=24, progress_color=ACCENT, fg_color='#CCD8CC', button_color='white',
                button_hover_color='#F4F8F2').pack(side='right', padx=(16, 6))
            if name == '原神锄大地':
                self.label(row, '固定末尾', 11, MUTED, fg_color='#E8EEE6', corner_radius=7, width=90, height=30).pack(side='right')
            else:
                arrows = ctk.CTkFrame(row, fg_color='transparent')
                arrows.pack(side='right')
                for delta, icon_name, available, text_label in [(-1, 'up', index > 0, '上移'), (1, 'down', index < 2, '下移')]:
                    btn = self.button(arrows, text_label, lambda n=name, d=delta: self.move_task(n, d), icon_name, width=69, height=32)
                    btn.pack(side='left', padx=3)
                    if not available:
                        btn.configure(state='disabled')

    def move_task(self, name, delta):
        if self.running():
            return
        old = self.order_names.index(name)
        new = old + delta
        if 0 <= new < len(self.order_names):
            self.order_names[old], self.order_names[new] = self.order_names[new], self.order_names[old]
            self.render_order()
            self.hero_desc.configure(text='执行顺序已调整，保存设置后生效。')

    def field(self, parent, key, title, hint, browse=False):
        row = ctk.CTkFrame(parent, fg_color='transparent')
        row.pack(fill='x', padx=20, pady=(0, 13))
        self.label(row, title, 12, MUTED, width=158, anchor='w').pack(side='left')
        var = tk.StringVar(value=str(self.config[key]))
        self.vars[key] = var
        if browse:
            self.button(row, '浏览', lambda k=key: self.browse(k), 'folder', width=78, height=38).pack(side='right', padx=(9, 0))
        if key == 'march_account':
            self.account_display = tk.StringVar()
            self.account_values = {'全部参与轮流的账号': 'all', '当前已登录的账号': ''}
            widget = ctk.CTkOptionMenu(row, variable=self.account_display, values=list(self.account_values),
                command=self.select_account, height=39, corner_radius=9, font=ui_font(), fg_color='#EAF2E6',
                button_color='#D9E7D7', button_hover_color='#C7DEC5', text_color=INK, dropdown_text_color=INK,
                dropdown_fg_color='white', dropdown_hover_color=SOFT)
            self.account_display.set('全部参与轮流的账号' if var.get() == 'all' else '当前已登录的账号')
        elif key in ['daily_name', 'long_name', 'long_kind'] or browse:
            widget = ctk.CTkComboBox(row, variable=var, values=['配置组', '一条龙'] if key == 'long_kind' else [],
                height=39, corner_radius=9, font=ui_font(), fg_color='#FCFDFB', text_color=INK,
                border_color=LINE, button_color='#EAF1E6', button_hover_color='#DCE9D7',
                dropdown_fg_color='white', dropdown_text_color=INK, dropdown_hover_color=SOFT,
                state='readonly' if key == 'long_kind' else 'normal')
        elif key.endswith('timeout'):
            holder = ctk.CTkFrame(row, fg_color='transparent')
            holder.pack(side='left', fill='x', expand=True)
            self.button(holder, '−', lambda v=var: self.step_timeout(v, -5), width=39, height=38).pack(side='left')
            widget = ctk.CTkEntry(holder, textvariable=var, height=39, width=94, justify='center', font=ui_font(),
                fg_color='#FCFDFB', border_color=LINE, text_color=INK, corner_radius=9)
            widget.pack(side='left', padx=7)
            self.button(holder, '+', lambda v=var: self.step_timeout(v, 5), width=39, height=38).pack(side='left')
            self.label(holder, '分钟', 12, MUTED).pack(side='left', padx=12)
            self.field_widgets[key] = widget
            return
        else:
            widget = ctk.CTkEntry(row, textvariable=var, placeholder_text=hint, height=39, corner_radius=9,
                                 font=ui_font(), fg_color='#FCFDFB', border_color=LINE, text_color=INK)
        widget.pack(side='left', fill='x', expand=True)
        self.field_widgets[key] = widget

    def step_timeout(self, variable, amount):
        if not self.running():
            try:
                variable.set(str(max(1, int(variable.get()) + amount)))
            except ValueError:
                variable.set('5')

    def select_account(self, text):
        self.vars['march_account'].set(self.account_values[text])

    def on_plan_change(self, key):
        if key == 'long_kind':
            self.update_choices()
        else:
            self.update_plan_details()

    def update_choices(self):
        self.field_widgets['daily_name'].configure(values=[x['name'] for x in self.catalog['onedragon']])
        kind = 'groups' if self.vars['long_kind'].get() == '配置组' else 'onedragon'
        self.field_widgets['long_name'].configure(values=[x['name'] for x in self.catalog[kind]])
        self.update_plan_details()

    def update_plan_details(self):
        for key, entries, label in [('daily_name', self.catalog['onedragon'], self.daily_detail),
            ('long_name', self.catalog['groups' if self.vars['long_kind'].get() == '配置组' else 'onedragon'], self.long_detail)]:
            name = self.vars[key].get()
            entry = next((x for x in entries if x['name'] == name), None)
            if entry:
                text = f'已识别 · {entry["count"]} 项任务：' + '、'.join(entry['tasks'][:6]) if entry['ready'] else '空组 / 无已启用任务：请在 BetterGI 添加任务或路线并保存，再重新扫描。'
                label.configure(text=text, text_color=ACCENT if entry['ready'] else '#98691B')
            else:
                label.configure(text='尚未选择已识别方案；扫描本机后可直接下拉选择。', text_color=MUTED)

    def browse(self, key):
        path = filedialog.askopenfilename(title='选择程序', filetypes=[('Windows 程序', '*.exe')], parent=self.root)
        if path:
            self.vars[key].set(path)
            if key == 'bettergi':
                self.catalog = discovery.bgi_catalog(path)
                self.update_choices()
            if key == 'zzz':
                self.update_zzz_detail()

    def scan_folder(self):
        if self.running() or self.scanning:
            return
        folder = filedialog.askdirectory(title='选择助手或游戏所在目录', parent=self.root)
        if folder:
            self.scan_machine(extra=[folder])

    def scan_machine(self, auto=False, extra=None):
        if self.running() or self.scanning:
            return
        self.scanning = True
        self.scan_button.configure(state='disabled', text='识别中…')
        self.adopt_button.configure(state='disabled')
        self.scan_note.configure(text='正在读取安装位置、BetterGI 方案与助手配置…')
        config = dict(self.config)
        for key in discovery.EXECUTABLES:
            config[key] = self.vars[key].get()
        def work():
            try:
                report = discovery.scan(config, extra)
                self.events.put(('scan_done', report))
            except Exception as exc:
                self.events.put(('scan_failed', str(exc)))
        threading.Thread(target=work, daemon=True).start()

    def on_scan_done(self, report):
        self.scanning = False
        self.scan_report = report
        self.catalog = report['bettergi']
        self.scan_button.configure(state='normal', text='重新扫描')
        self.adopt_button.configure(state='normal')
        count = len(report['chosen'])
        self.scan_note.configure(text=f'已找到 {count}/6 个程序位置；一条龙 {len(self.catalog["onedragon"])} 个，配置组 {len(self.catalog["groups"])} 个。')
        for key in discovery.EXECUTABLES:
            self.field_widgets[key].configure(values=[x['path'] for x in report['paths'][key]])
        self.update_choices()
        accounts = report['march'].get('accounts', [])
        rotating = [x for x in accounts if x.get('rotate')]
        self.account_values = {f'全部参与轮流的账号（{len(rotating)} 个）': 'all', '当前已登录的账号': ''}
        for account in accounts:
            self.account_values[f'{account["name"]} · 尾号{str(account["uid"])[-4:]}'] = str(account['uid'])
        self.field_widgets['march_account'].configure(values=list(self.account_values))
        selected = next((text for text, value in self.account_values.items() if value == self.vars['march_account'].get()), '当前已登录的账号')
        self.account_display.set(selected)
        self.march_detail.configure(text=('轮流已就绪：' + '、'.join(x['name'] for x in rotating)) if report['march'].get('effective') else '请先在三月七小助手中完成账号登录与轮流设置。')
        self.update_zzz_detail(report.get('zzz'))

    def adopt_scan(self):
        if not self.scan_report or self.running():
            return
        try:
            result = discovery.suggested_settings(self.read_config(), self.scan_report)
        except (ValueError, OSError) as exc:
            messagebox.showerror('无法采用', str(exc))
            return
        for key, variable in self.vars.items():
            variable.set(str(result[key]))
        self.config['last_scan_device'] = discovery.device_tag()
        self.account_display.set(next(text for text, value in self.account_values.items() if value == 'all'))
        self.update_choices()
        self.update_zzz_detail()
        self.save()
        self.scan_note.configure(text='已采用并保存识别结果 · 星铁使用全部参与轮流的账号。')

    def update_zzz_detail(self, status=None):
        if not hasattr(self, 'zzz_detail'):
            return
        status = status or discovery.zzz_status(self.vars.get('zzz').get() if 'zzz' in self.vars else self.config['zzz'])
        ready = [x for x in status['instances'] if x['ready']]
        if ready:
            text = '已配置游戏路径：' + '、'.join(x['name'] for x in ready)
            if not any(x['has_power_plan'] for x in ready):
                text += '。尚无体力计划；基础日常可用，刷本需另行配置。'
        else:
            text = '尚未配置账号游戏路径。可先应用基础日常模板，再在原助手中确认游戏登录。'
        self.zzz_detail.configure(text=text, text_color=ACCENT if ready else '#98691B')

    def preview_zzz(self):
        if self.running():
            return
        exe, game = self.vars['zzz'].get(), self.vars['zenless'].get()
        instance = self.vars['zzz_instance'].get()
        try:
            plan = setup_profiles.make_zzz_plan(exe, game, instance)
        except Exception as exc:
            messagebox.showerror('暂不能生成配置', str(exc))
            return
        dialog = ctk.CTkToplevel(self.root)
        dialog.title('绝区零基础日常 · 配置预览')
        dialog.geometry('650x560')
        dialog.transient(self.root)
        dialog.grab_set()
        self.label(dialog, '先看一眼，再一键应用', 23, bold=True).pack(anchor='w', padx=28, pady=(25, 8))
        self.label(dialog, f'目标账号：{instance}   ·   自动备份后再修改', 12, MUTED).pack(anchor='w', padx=28)
        region_row = ctk.CTkFrame(dialog, fg_color='transparent')
        region_row.pack(fill='x', padx=28, pady=15)
        self.label(region_row, '游戏区服', 13, MUTED).pack(side='left')
        region_var = tk.StringVar(value='国服')
        current = discovery.zzz_status(exe)
        target = next((x for x in current['instances'] if str(x['idx']) == instance), {})
        region_var.set(next((k for k, v in setup_profiles.REGIONS.items() if v == target.get('game_region')), '国服'))
        ctk.CTkOptionMenu(region_row, values=list(setup_profiles.REGIONS), variable=region_var,
            fg_color=ACCENT, button_color=ACCENT, font=ui_font(), width=160).pack(side='right')
        items = self.card(dialog)
        items.pack(fill='x', padx=28, pady=(0, 12))
        self.label(items, '将启用：' + '、'.join(plan['description']), 13, justify='left', wraplength=550).pack(anchor='w', padx=17, pady=15)
        self.label(items, '不包含刷本、周常、高难和物品分解。\n咖啡后自动刷本会关闭；已有体力计划会保留。', 12, MUTED, justify='left').pack(anchor='w', padx=17, pady=(0, 15))
        self.label(dialog, '将更新的文件：\n' + '\n'.join(x['relative'] for x in plan['changes']),
                   11, MUTED, justify='left', wraplength=590).pack(anchor='w', padx=28, pady=(2, 15))
        self.label(dialog, '应用前请关闭绝区零助手和游戏。应用后先用原助手验证登录、画面和模型。',
                   11, MUTED, wraplength=590, justify='left').pack(anchor='w', padx=28)
        actions = ctk.CTkFrame(dialog, fg_color='transparent')
        actions.pack(side='bottom', fill='x', padx=28, pady=22)
        def apply():
            try:
                for relative, before_hash in plan['snapshots'].items():
                    path = setup_profiles.target_file(Path(plan['root']), relative)
                    now = path.read_bytes() if path.exists() else None
                    if setup_profiles.digest(now) != before_hash:
                        raise RuntimeError('配置已变化，请关闭预览并重新生成')
                fresh = setup_profiles.make_zzz_plan(exe, game, instance, setup_profiles.REGIONS[region_var.get()])
                # 确保预览之后未发生修改，避免覆盖另一个配置窗口的编辑。
                old_before = {x['relative']: setup_profiles.digest(x['before']) for x in plan['changes']}
                for x in fresh['changes']:
                    if x['relative'] in old_before and setup_profiles.digest(x['before']) != old_before[x['relative']]:
                        raise RuntimeError('配置已变化，请关闭预览并重新生成')
                backup = setup_profiles.apply_plan(fresh, self.home / 'config-backups')
                self.config['last_zzz_backup'] = str(backup)
                self.enabled_vars['绝区零日常'].set(True)
                self.update_zzz_detail()
                self.save()
                dialog.destroy()
                messagebox.showinfo('基础日常已配置', '已备份并应用，可在设置页还原。\n先在原助手中确认游戏登录和基础运行；刷本目标仍需你指定。')
            except Exception as exc:
                messagebox.showerror('配置没有完成', str(exc), parent=dialog)
        self.button(actions, '取消', dialog.destroy, width=100).pack(side='left')
        self.button(actions, '备份并应用', apply, 'check', True, width=160).pack(side='right')

    def restore_zzz(self):
        if self.running():
            return
        backup = self.config.get('last_zzz_backup')
        if not backup:
            messagebox.showinfo('还没有备份', '应用基础日常模板后，会在这里提供还原入口。')
            return
        if messagebox.askyesno('还原配置', '将恢复上次应用模板前的绝区零配置，是否继续？'):
            try:
                setup_profiles.restore_backup(Path(backup), self.vars['zzz'].get())
                self.config.pop('last_zzz_backup', None)
                self.enabled_vars['绝区零日常'].set(False)
                self.update_zzz_detail()
                self.save()
                messagebox.showinfo('已还原', '已恢复模板应用前的配置；本轮队列暂不选择绝区零。')
            except Exception as exc:
                messagebox.showerror('无法还原', str(exc))

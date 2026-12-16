import json
from pathlib import Path
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox
import customtkinter as ctk
from app_paths import DATA_DIR, VERSION, DEFAULT_REPOSITORY
from core import save_json
import updater


class UpdateUI:
    def update_options(self):
        path = DATA_DIR / 'updates.json'
        try:
            options = json.loads(path.read_text(encoding='utf-8'))
            options['repository'] = options.get('repository') or DEFAULT_REPOSITORY
            return options
        except (OSError, ValueError):
            return {'repository': DEFAULT_REPOSITORY, 'check_at_startup': True}

    def update_dialog(self):
        dialog = ctk.CTkToplevel(self.root)
        dialog.title('软件更新')
        dialog.geometry('570x310')
        dialog.transient(self.root)
        options = self.update_options()
        self.label(dialog, f'当前版本 {VERSION}', 22, bold=True).pack(anchor='w', padx=25, pady=(25, 10))
        self.label(dialog, 'GitHub 仓库（用户名/仓库名）', 12).pack(anchor='w', padx=25)
        repo = tk.StringVar(value=options.get('repository', ''))
        ctk.CTkEntry(dialog, textvariable=repo, placeholder_text=DEFAULT_REPOSITORY, height=38).pack(fill='x', padx=25, pady=10)
        auto = tk.BooleanVar(value=options.get('check_at_startup', True))
        ctk.CTkCheckBox(dialog, text='启动时检查更新', variable=auto).pack(anchor='w', padx=25, pady=10)
        def save():
            value = repo.get().strip() or DEFAULT_REPOSITORY
            try:
                if value:
                    updater.validate_repo(value)
                save_json(DATA_DIR / 'updates.json', {'repository': value, 'check_at_startup': auto.get()})
                dialog.destroy()
                if value:
                    self.check_update(False)
                else:
                    messagebox.showinfo('更新设置已保存', '创建 GitHub 仓库并发布安装包后，填入仓库名即可启用在线更新。')
            except Exception as exc:
                messagebox.showerror('设置无效', str(exc), parent=dialog)
        self.button(dialog, '保存并检查', save, primary=True).pack(anchor='e', padx=25, pady=14)

    def check_update(self, automatic=True):
        options = self.update_options()
        if not options.get('repository') or (automatic and not options.get('check_at_startup', True)):
            return
        def work():
            try:
                self.events.put(('update_result', (updater.check(options['repository']), automatic)))
            except Exception as exc:
                if not automatic:
                    self.events.put(('update_error', str(exc)))
        threading.Thread(target=work, daemon=True).start()

    def update_event(self, kind, value):
        if kind == 'update_result':
            info, automatic = value
            if not info:
                if not automatic:
                    messagebox.showinfo('软件更新', '当前已经是最新稳定版。')
            elif self.running():
                self.hero_desc.configure(text='发现新版本；本轮结束后可在软件更新中下载。')
            elif messagebox.askyesno('发现新版本', f'{info["version"]}\n{info["notes"]}\n\n现在下载并安装？安装时将关闭管家。'):
                def work():
                    try:
                        self.events.put(('update_ready', str(updater.download(info, DATA_DIR / 'updates'))))
                    except Exception as exc:
                        self.events.put(('update_error', str(exc)))
                threading.Thread(target=work, daemon=True).start()
        elif kind == 'update_ready':
            if self.running() or self.scanning:
                messagebox.showinfo('更新已下载', '当前有任务或扫描正在进行，请结束后重新检查更新再安装。')
            else:
                self.root.destroy()
                subprocess.Popen([value])
        elif kind == 'update_error':
            messagebox.showerror('更新没有完成', value)

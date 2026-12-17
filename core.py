"""串行任务引擎。未获完成证据时绝不按成功推进。"""
from __future__ import annotations
import codecs
import copy
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import traceback
import uuid
import zipfile

import platform_win as win

DEFAULT = {
    'bettergi': r'E:\BetterGI\BetterGI.exe',
    'march': r'D:\March7thAssistant_full\m7a.exe',
    'zzz': r'D:\ZenlessZoneZero-OneDragon\OneDragon-RuntimeLauncher.exe',
    'genshin': r'E:\miHoYo Launcher\games\Genshin Impact Game\YuanShen.exe',
    'starrail': r'E:\miHoYo Launcher\games\Star Rail Game\StarRail.exe',
    'zenless': r'E:\miHoYo Launcher\games\ZenlessZoneZero Game\ZenlessZoneZero.exe',
    'daily_name': '', 'long_name': '', 'long_kind': '配置组',
    'march_account': 'all', 'zzz_instance': '1',
    'order': ['原神日常', '星铁日常', '绝区零日常'],
    'enabled': ['原神日常', '星铁日常', '绝区零日常', '原神锄大地'],
    'daily_timeout': 120, 'long_timeout': 720, 'twin_timeout': 10,
}

ERROR_LEVEL = re.compile(r'\[(?:ERR(?:OR)?|FATAL|CRITICAL)\]|\b(?:ERROR|CRITICAL)\b|Traceback \(most recent call last\)|未处理异常|Unhandled exception', re.I)
WARN_LEVEL = re.compile(r'\[(?:WRN|WARN(?:ING)?)\]|\bWARNING\b', re.I)
LOG_HEADER = re.compile(r'^\[?\d{2}:\d{2}:\d{2}|^\d{4}-\d{2}-\d{2}|^\s*\[(?:INF|DBG|ERR|WRN)\]')


class Cancelled(Exception):
    pass


class CleanupFailed(RuntimeError):
    """未能释放游戏或会话时，禁止重试和回退。"""


def save_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temp, path)


class RunLog:
    def __init__(self, folder: Path, callback=None):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.callback = callback or (lambda *a: None)
        self.files = {name: (folder / name).open('a', encoding='utf-8', buffering=1)
                      for name in ['normal.log', 'errors.log', 'warnings.log', 'combined.log']}
        self.error_count = 0
        self.lock = threading.Lock()
        self.levels = {}

    def write(self, level: str, message: str, source: str = '管理器') -> None:
        line = f'{datetime.now().astimezone().isoformat(timespec="seconds")} [{level}] [{source}] {message.rstrip()}\n'
        name = 'errors.log' if level == 'ERROR' else 'warnings.log' if level == 'WARNING' else 'normal.log'
        with self.lock:
            self.files['combined.log'].write(line)
            self.files[name].write(line)
            if level == 'ERROR':
                self.error_count += 1
        self.callback('log', line)

    def raw(self, source: str, line: str) -> None:
        # CLI JSON contains keys such as error:null; keys are not log levels.
        clean = re.sub(r'\x1b\[[0-9;]*m', '', line).strip()
        record = None
        try:
            value = json.loads(clean)
            if isinstance(value, dict) and value.get('schema') == 1 and 'status' in value:
                record = value
        except ValueError:
            pass
        if record is not None:
            def failed(item):
                return (item.get('status') in ('failed', 'failure', 'error')
                        or item.get('exit_code') not in (None, 0)
                        or bool(item.get('error')) or bool(item.get('lock_error')))
            accounts = (record.get('rotation') or {}).get('accounts', [])
            level = 'ERROR' if failed(record) or any(failed(a) for a in accounts) else 'INFO'
        else:
            level = ('ERROR' if ERROR_LEVEL.search(clean) else
                     'WARNING' if WARN_LEVEL.search(clean) else
                     'INFO' if LOG_HEADER.search(clean) else self.levels.get(source, 'INFO'))
        self.levels[source] = level
        self.write(level, line, source)

    def close(self) -> None:
        with self.lock:
            for f in self.files.values():
                f.close()


class LogTail:
    """只读取本轮新增字节；跨日新文件从头读，保留多行堆栈和不完整 UTF8 字符。"""
    def __init__(self, roots: list[Path], log: RunLog):
        self.roots, self.log = roots, log
        self.positions = {}
        self.decoders = {}
        self.pending = {}
        self.lines = []
        for p in self.paths():
            self.positions[p] = p.stat().st_size

    def paths(self):
        found = set()
        for root in self.roots:
            if root.is_dir():
                found.update(p for p in root.rglob('*') if p.is_file() and p.suffix.lower() in {'.log', '.txt'})
        return sorted(found)

    def poll(self, final=False):
        current = []
        for p in self.paths():
            try:
                size = p.stat().st_size
                offset = self.positions.get(p, 0)
                if size < offset:
                    offset = 0
                    self.decoders.pop(p, None)
                    self.pending.pop(p, None)
                with p.open('rb') as f:
                    f.seek(offset)
                    chunk = f.read()
                    self.positions[p] = f.tell()
                decoder = self.decoders.setdefault(p, codecs.getincrementaldecoder('utf-8')('replace'))
                text = self.pending.get(p, '') + decoder.decode(chunk)
                parts = text.split('\n')
                self.pending[p] = parts.pop()
                if final and self.pending[p]:
                    parts.append(self.pending.pop(p))
                for line in parts:
                    current.append((str(p), line.rstrip('\r')))
                    self.log.raw(str(p), line.rstrip('\r'))
                    raw_dir = self.log.folder / 'raw'
                    raw_dir.mkdir(exist_ok=True)
                    # 路径哈希防止同名文件互相覆盖
                    import hashlib
                    name = hashlib.sha256(str(p).encode()).hexdigest()[:8] + '-' + p.name
                    with (raw_dir / name).open('a', encoding='utf-8') as out:
                        out.write(line + '\n')
            except OSError as exc:
                self.log.write('WARNING', f'暂时无法读取日志 {p.name}: {exc}')
        self.lines.extend(current)
        return current


def load_bgi_plan(exe: str, name: str, kind: str) -> dict:
    if not name.strip():
        raise ValueError(f'请填写 BetterGI 的{kind}名称')
    directory = Path(exe).parent / 'User' / ('OneDragon' if kind == '一条龙' else 'ScriptGroup')
    matches = []
    for p in directory.glob('*.json'):
        try:
            data = json.loads(p.read_text(encoding='utf-8-sig'))
            actual = data.get('Name', data.get('name', p.stem))
            if actual == name:
                matches.append(data)
        except (ValueError, OSError):
            continue
    if len(matches) != 1:
        raise ValueError(f'未找到唯一的{kind}“{name}”，请先在 BetterGI 保存方案（必须完全同名）')
    data = matches[0]
    if kind == '一条龙':
        action = data.get('CompletionAction', data.get('completionAction', ''))
        if action in ('关机', '重启', '睡眠', '休眠'):
            raise ValueError(f'方案“{name}”完成后会{action}，请先在 BetterGI 改为无操作或关闭游戏')
        if 'TaskEnabledList' in data and not any(data['TaskEnabledList'].values()):
            raise ValueError(f'一条龙“{name}”没有启用的任务，请先在 BetterGI 中配置并保存')
    else:
        projects = data.get('projects', data.get('Projects', []))
        enabled = [x for x in projects if isinstance(x, dict) and
                   x.get('status', x.get('Status', 'Enabled')) not in ('Disabled', '禁用', 1)
                   and x.get('enabled', x.get('Enabled', True))]
        if not enabled:
            raise ValueError(f'配置组“{name}”是空组或所有脚本被禁用，请先在 BetterGI 添加脚本/路线并保存')
    return data


def bgi_finished(lines, name: str, kind: str, target_session: int, sessions=None) -> bool:
    sessions = sessions if sessions is not None else {}
    for source, line in lines:
        # 身份标签在日志头，正文通常在下一行，状态需要跨轮询保留。
        match = re.search(r':S(\d+):', line)
        if match:
            sessions[source] = int(match.group(1))
        if sessions.get(source) != target_session:
            continue
        if kind == '一条龙' and '一条龙和配置组任务结束' in line:
            return True
        if kind == '配置组' and re.search(r'配置组\s*["“]?' + re.escape(name) + r'["”]?\s+执行结束', line):
            return True
    return False


def zzz_records_ok(root: Path, instance: str, started: float) -> tuple[bool, str]:
    """启动器退出码可能不反映子任务失败，核对当前已启用应用的落盘状态。"""
    import yaml
    for idx in instance.split(','):
        folder = root / 'config' / f'{int(idx):02d}'
        cfg = folder / 'one_dragon' / '_group.yml'
        if not cfg.exists():
            return False, f'缺少实例 {idx} 日常组配置'
        data = yaml.safe_load(cfg.read_text(encoding='utf-8')) or {}
        apps = [x['app_id'] for x in data.get('app_list', []) if x.get('enabled')]
        if not apps:
            return False, '日常组为空'
        for app in apps:
            record = folder / 'app_run_record' / f'{app}.yml'
            if not record.exists():
                return False, f'{app} 缺少完成记录'
            status = yaml.safe_load(record.read_text(encoding='utf-8')) or {}
            if status.get('run_status') != 1:
                return False, f'{app} 状态不是成功：{status.get("run_status")}'
            # 当天已经成功而被助手跳过的任务可复用；过期记录不能当成功。
            from datetime import timedelta
            game_day = (datetime.now() - timedelta(hours=4)).strftime('%Y%m%d')
            if str(status.get('dt', '')).replace('-', '') != game_day:
                return False, f'{app} 完成记录不是当前游戏日'
    return True, '已启用应用均有当前游戏日成功记录'


def decode_cli_output(data: bytes) -> str:
    """Some Windows launchers emit GB18030 despite PYTHONIOENCODING."""
    for encoding in ('utf-8-sig', 'gb18030'):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    return data.decode('utf-8', errors='replace')


def zzz_recovered_wait_errors(lines) -> int:
    """Only forgive the known loading probe when this source later proves recovery."""
    recovered = 0
    successful_sources = set()
    for source, line in reversed(lines):
        clean = re.sub(r'\x1b\[[0-9;]*m', '', line)
        if re.search(r'\[INFO\].*指令\[\s*等待大世界画面\s*\]\s*执行成功\s+返回状态\s+大世界', clean):
            successful_sources.add(source)
        elif ERROR_LEVEL.search(clean):
            if source in successful_sources and re.search(
                    r'\[ERROR\].*指令\[\s*等待大世界画面\s*\]\s*执行失败\s+返回状态\s+未到达大世界\s*$', clean):
                recovered += 1
    return recovered


class Engine:
    def __init__(self, config: dict, home: Path, callback=None, simulate=False):
        self.config = copy.deepcopy(config)
        self.home = home
        self.callback = callback or (lambda *a: None)
        self.simulate = simulate
        self.stop = threading.Event()
        self.recovered_errors = 0
        self.folder = home / 'runs' / (datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6])
        self.summary = {'started': datetime.now().astimezone().isoformat(), 'simulation': simulate,
                        'status': 'running', 'tasks': []}

    def check(self) -> list[str]:
        c = self.config
        errors = []
        if not c['enabled']:
            errors.append('没有勾选任务')
        for key in ['daily_timeout', 'long_timeout', 'twin_timeout']:
            try:
                if int(c[key]) <= 0:
                    raise ValueError()
            except (ValueError, TypeError):
                errors.append(f'{key} 必须是大于 0 的分钟数')
        if self.simulate:
            return errors
        needed = set()
        for task in c['enabled']:
            needed.update({'原神日常': ['bettergi', 'genshin'], '原神锄大地': ['bettergi', 'genshin'],
                           '星铁日常': ['march', 'starrail'], '绝区零日常': ['zzz', 'zenless']}[task])
        for key in needed:
            if not Path(c[key]).is_file():
                errors.append(f'找不到程序 {key}: {c[key]}')
        for task, key, kind in [('原神日常', 'daily_name', '一条龙'), ('原神锄大地', 'long_name', c['long_kind'])]:
            if task in c['enabled']:
                try:
                    load_bgi_plan(c['bettergi'], c[key], kind)
                except ValueError as exc:
                    errors.append(str(exc))
        if '原神锄大地' in c['enabled']:
            config_file = Path(c['bettergi']).parent / 'User' / 'config.json'
            try:
                settings = json.loads(config_file.read_text(encoding='utf-8-sig'))
                start_config = settings.get('genshinStartConfig', settings.get('GenshinStartConfig', {}))
                if start_config.get('linkedStartEnabled', start_config.get('LinkedStartEnabled', False)):
                    errors.append('请在 BetterGI 关闭“同时启动原神”，以免打开主程序时在主桌面提前启动游戏')
            except (OSError, ValueError):
                errors.append('无法检查 BetterGI 启动配置，请先在 BetterGI 保存设置')
        if '绝区零日常' in c['enabled'] and not re.fullmatch(r'[1-9]\d*(,[1-9]\d*)*', c['zzz_instance']):
            errors.append('绝区零实例请填写数字，例如 1 或 1,2')
        elif '绝区零日常' in c['enabled']:
            from discovery import zzz_status
            instances = {str(x['idx']): x for x in zzz_status(c['zzz'])['instances']}
            for idx in c['zzz_instance'].split(','):
                if idx not in instances or not instances[idx]['ready']:
                    errors.append(f'绝区零账号 {idx} 尚未配置有效游戏路径，可在设置页应用基础日常模板')
        if not C_admin():
            errors.append('请通过“以管理员身份启动”入口打开管理器，才能管理游戏进程和分身')
        # 既有任务/游戏不接管，不按进程名一刀切关闭。
        running = win.processes([c[k] for k in ['bettergi', 'march', 'zzz', 'genshin', 'starrail', 'zenless']] +
                               [str(Path(c['march']).parent / x) for x in ['March7th Launcher.exe', 'March7th Assistant.exe']])
        if running:
            errors.append('开始前请关闭已打开的游戏和助手：' + '、'.join(sorted({p.name() for p in running})))
        if win.child_session() is not None:
            errors.append('开始前请先注销已有桌面分身；管理器仅接管自己这一轮创建的分身')
        return errors

    def cancelled(self):
        if self.stop.is_set():
            raise Cancelled('用户已停止任务')

    def sleep(self, seconds):
        if self.stop.wait(seconds):
            raise Cancelled('用户已停止任务')

    def run(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        self.log = RunLog(self.folder, self.callback)
        self.callback('folder', str(self.folder))
        try:
            issues = self.check()
            if issues:
                raise RuntimeError('\n'.join(issues))
            tasks = [x for x in self.config['order'] if x in self.config['enabled']]
            if '原神锄大地' in self.config['enabled']:
                tasks.append('原神锄大地')
            for name in tasks:
                self.cancelled()
                record = {'name': name, 'status': 'running', 'started': datetime.now().astimezone().isoformat()}
                self.summary['tasks'].append(record)
                save_json(self.folder / 'summary.json', self.summary)
                self.callback('task', (name, '执行中'))
                self.log.write('INFO', f'开始：{name}')
                task_errors_before = self.log.error_count - self.recovered_errors
                try:
                    if self.simulate:
                        self.sleep(.2)
                        self.log.write('INFO', '模拟：等待任务完成证据 → 关闭目标游戏和助手（未操作真实程序）')
                    elif name == '原神锄大地':
                        self.run_long()
                    elif name == '原神日常':
                        self.run_bgi(False)
                    else:
                        self.run_cli(name)
                    if self.log.error_count - self.recovered_errors > task_errors_before:
                        raise RuntimeError(f'{name}结束或清理期间出现错误，请检查 errors.log')
                    record['status'] = 'success'
                    self.callback('task', (name, '已完成'))
                except BaseException:
                    record['status'] = 'cancelled' if self.stop.is_set() else 'failed'
                    self.callback('task', (name, '已停止' if self.stop.is_set() else '失败'))
                    raise
                finally:
                    record['ended'] = datetime.now().astimezone().isoformat()
                    save_json(self.folder / 'summary.json', self.summary)
            self.summary['status'] = 'success'
            self.log.write('INFO', '所有已选任务执行完成')
        except Cancelled as exc:
            self.summary['status'] = 'cancelled'
            self.log.write('WARNING', str(exc))
        except Exception:
            self.summary['status'] = 'failed'
            self.log.write('ERROR', traceback.format_exc())
        finally:
            self.summary['ended'] = datetime.now().astimezone().isoformat()
            self.summary['error_lines'] = self.log.error_count
            self.summary['recovered_error_lines'] = self.recovered_errors
            save_json(self.folder / 'summary.json', self.summary)
            self.log.close()
            self.callback('done', self.summary)
        return self.summary

    def run_cli(self, name: str):
        c = self.config
        star = name == '星铁日常'
        exe = c['march' if star else 'zzz']
        root = Path(exe).parent
        if star:
            result = subprocess.run([exe, '--status'], capture_output=True, timeout=30, creationflags=win.HIDDEN)
            state = json.loads(result.stdout.decode('utf-8-sig'))
            if not state.get('first_run_completed') or state.get('active_run') or not state.get('game_path_exists'):
                raise RuntimeError('星铁助手尚未就绪，检查首次确认、游戏路径及是否有其他任务运行')
            if c['march_account'] == 'all':
                accounts = state.get('accounts', {})
                if not accounts.get('effective') or not any(x.get('rotate') for x in accounts.get('list', [])):
                    raise RuntimeError('三月七没有可用的轮流账号，请先在原助手完成账号设置')
            args = ['routine', '--after-finish', 'None', '--json']
            if c['march_account'].strip():
                args += ['--account', c['march_account'].strip()]
            roots = [Path(state['logs_dir'])]
        else:
            args = ['--onedragon', '--instance', c['zzz_instance']]
            roots = [root / '.log']
        tail = LogTail(roots, self.log)
        capture = self.folder / (('march' if star else 'zzz') + '-stdout.log')
        errors_before = self.log.error_count
        proc = None
        try:
            with capture.open('wb') as out:
                env = os.environ.copy()
                env['PYTHONIOENCODING'] = 'utf-8'
                env['M7A_RUN_TRIGGER'] = 'daily-manager'
                # 清理打包管理器传给第三方 PyInstaller 应用的环境。
                for key in list(env):
                    if key.startswith('_PYI') or key == '_MEIPASS2':
                        env.pop(key)
                env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
                proc = subprocess.Popen([exe, *args], cwd=str(root), stdout=out, stderr=subprocess.STDOUT,
                                        env=env, creationflags=win.HIDDEN)
                deadline = time.monotonic() + int(c['daily_timeout']) * 60
                while proc.poll() is None:
                    self.cancelled()
                    tail.poll()
                    if time.monotonic() > deadline:
                        raise TimeoutError(f'{name}超过时间限制')
                    self.sleep(1)
            tail.poll(final=True)
            text = decode_cli_output(capture.read_bytes())
            for line in text.splitlines():
                self.log.raw(name + '-stdout', line)
            if proc.returncode != 0:
                raise RuntimeError(f'{name}退出码为 {proc.returncode}')
            if star:
                records = []
                for line in text.splitlines():
                    try:
                        obj = json.loads(line)
                        if isinstance(obj, dict):
                            records.append(obj)
                    except ValueError:
                        pass
                if not records or records[-1].get('status') not in ('success', 'completed'):
                    raise RuntimeError('星铁未返回明确成功的运行记录，保留日志供核对')
            else:
                ok, why = zzz_records_ok(root, c['zzz_instance'], time.time())
                if not ok:
                    raise RuntimeError('绝区零完成核验失败：' + why)
                recovered = zzz_recovered_wait_errors(
                    tail.lines + [(name + '-stdout', line) for line in text.splitlines()])
                self.recovered_errors += recovered
                if recovered:
                    self.log.write('WARNING', f'绝区零加载重试已恢复：{recovered} 条错误日志已有同源后续成功证据；完成记录核验通过。原始错误仍保留。')
            if self.log.error_count - errors_before > (0 if star else recovered):
                raise RuntimeError(f'{name}本轮日志含错误，已停止队列，请检查 errors.log')
        finally:
            if star and proc and proc.poll() is None:
                try:
                    subprocess.run([exe, '--control', 'current', 'stop'], timeout=20, capture_output=True,
                                   creationflags=win.HIDDEN)
                    proc.wait(timeout=15)
                except (subprocess.SubprocessError, OSError):
                    pass
            paths = [exe, c['starrail' if star else 'zenless']]
            if star:
                paths += [str(root / 'March7th Launcher.exe'), str(root / 'March7th Assistant.exe')]
            win.close_exact(paths, win.session_id(os.getpid()), lambda level, msg: self.log.write(level, msg))
            tail.poll(final=True)

    def ensure_bgi_clear(self):
        remaining = win.processes([self.config['bettergi'], self.config['genshin']])
        if remaining or win.child_session() is not None:
            raise CleanupFailed('分身或游戏尚未完全退出，禁止同时启动新的尝试；请先检查残留进程')

    def run_long(self):
        attempts = self.summary.setdefault('long_attempts', [])
        for number in range(1, 4):
            self.cancelled()
            self.ensure_bgi_clear()
            attempt = {'attempt': number, 'mode': 'desktop_twin', 'status': 'running',
                       'started': datetime.now().astimezone().isoformat()}
            attempts.append(attempt)
            save_json(self.folder / 'summary.json', self.summary)
            errors_before = self.log.error_count
            self.callback('task', ('原神锄大地', f'分身尝试 {number}/3'))
            self.log.write('INFO', f'长任务：桌面分身第 {number}/3 次尝试')
            try:
                self.run_bgi(True)
                if self.log.error_count > errors_before:
                    raise RuntimeError('分身尝试结束或清理期间出现错误')
                attempt['status'] = 'success'
                self.summary['long_execution_mode'] = 'desktop_twin'
                return
            except (Cancelled, CleanupFailed):
                attempt['status'] = 'cancelled' if self.stop.is_set() else 'cleanup_failed'
                raise
            except Exception as exc:
                attempt['status'] = 'failed'
                attempt['error'] = str(exc)
                self.log.write('ERROR', f'分身第 {number}/3 次执行失败：\n{traceback.format_exc()}')
                # 错误仍保留供诊断，但已通过重试或回退处理的尝试不使最终成功变成失败。
                self.recovered_errors += self.log.error_count - errors_before
                self.ensure_bgi_clear()
                if number < 3:
                    self.log.write('WARNING', '已清理本次分身与游戏，3 秒后重试；手动停止不会触发回退')
                    self.sleep(3)
            finally:
                attempt['ended'] = datetime.now().astimezone().isoformat()
                save_json(self.folder / 'summary.json', self.summary)
        self.cancelled()
        self.ensure_bgi_clear()
        attempt = {'attempt': 4, 'mode': 'main_desktop', 'status': 'running',
                   'started': datetime.now().astimezone().isoformat()}
        attempts.append(attempt)
        self.summary['long_execution_mode'] = 'main_desktop'
        self.log.write('WARNING', '桌面分身连续失败 3 次，自动切换主桌面执行同一个长任务；会占用主桌面的键鼠')
        self.callback('task', ('原神锄大地', '回退主桌面执行'))
        save_json(self.folder / 'summary.json', self.summary)
        try:
            self.run_bgi(True, use_twin=False)
            attempt['status'] = 'success'
        except BaseException:
            attempt['status'] = 'cancelled' if self.stop.is_set() else 'failed'
            raise
        finally:
            attempt['ended'] = datetime.now().astimezone().isoformat()
            save_json(self.folder / 'summary.json', self.summary)

    def run_bgi(self, long: bool, use_twin: bool | None = None):
        use_twin = long if use_twin is None else use_twin
        c = self.config
        exe = c['bettergi']
        root = Path(exe).parent
        name, kind = (c['long_name'], c['long_kind']) if long else (c['daily_name'], '一条龙')
        load_bgi_plan(exe, name, kind)
        main_session = win.session_id(os.getpid())
        target = main_session
        twin = None
        tail = LogTail([root / 'log'], self.log)
        errors_before = self.log.error_count
        sessions = {}
        try:
            if use_twin:
                self.callback('task', ('原神锄大地', '等待分身登录'))
                self.log.write('INFO', '请求 BetterGI 桌面分身。首次请在 BetterGI 点击启动分身并登录；不会代填密码。')
                try:
                    win.request_twin_window(exe)
                except RuntimeError as exc:
                    self.log.write('WARNING', str(exc))
                deadline = time.monotonic() + int(c['twin_timeout']) * 60
                while True:
                    self.cancelled()
                    tail.poll()
                    if self.log.error_count > errors_before:
                        raise RuntimeError('BetterGI 桌面分身启动日志报告错误，将清理后重试')
                    twin = win.child_session()
                    if twin is not None and twin != main_session and win.processes([exe], twin):
                        target = twin
                        break
                    if time.monotonic() > deadline:
                        raise TimeoutError('等待 BetterGI 桌面分身超时；请先在 BetterGI 修复分身连接')
                    self.sleep(1)
                self.log.write('INFO', f'分身就绪，会话 {target}；长任务只会在此会话执行')
                self.callback('task', ('原神锄大地', '执行中（分身）'))
            args = ['startOneDragon', name] if kind == '一条龙' else ['--startGroups', name]
            # 连接准备产生的日志不能成为任务结束证据。
            tail.poll()
            errors_before = self.log.error_count
            if use_twin:
                win.launch_in_child(exe, args, target)
            else:
                subprocess.Popen([exe, *args], cwd=str(root))
            deadline = time.monotonic() + int(c['long_timeout' if long else 'daily_timeout']) * 60
            seen = False
            while True:
                self.cancelled()
                lines = tail.poll()
                if bgi_finished(lines, name, kind, target, sessions):
                    self.log.write('INFO', f'已收到 {name} 的任务结束日志证据')
                    self.sleep(2)
                    tail.poll(final=True)
                    if self.log.error_count > errors_before:
                        raise RuntimeError('BetterGI 流程已结束，但本轮存在错误，已停止队列')
                    break
                live = win.processes([exe], target)
                seen = seen or bool(live)
                if seen and not live:
                    raise RuntimeError('BetterGI 已退出，但没有收到本轮完成证据；不能判为成功')
                if time.monotonic() > deadline:
                    raise TimeoutError('BetterGI 未在时限内提供任务完成证据')
                if use_twin and win.child_session() != target:
                    raise RuntimeError('桌面分身已断开或切换，停止长任务')
                self.sleep(1)
        finally:
            cleanup_errors = []
            try:
                if use_twin:
                    twin = twin or win.child_session()
                    if twin is not None and twin != main_session:
                        win.close_exact([c['genshin'], exe], twin, lambda level, msg: self.log.write(level, msg))
                        if win.child_session() == twin:
                            if not __import__('ctypes').windll.wtsapi32.WTSLogoffSession(None, twin, True):
                                raise CleanupFailed('分身注销失败，请在 BetterGI 中手动注销')
            except Exception as exc:
                cleanup_errors.append(str(exc))
            try:
                win.close_exact([c['genshin'], exe], main_session, lambda level, msg: self.log.write(level, msg))
            except Exception as exc:
                cleanup_errors.append(str(exc))
            finally:
                tail.poll(final=True)
            if cleanup_errors:
                raise CleanupFailed('任务清理失败，已停止：' + '；'.join(cleanup_errors))


def C_admin() -> bool:
    import ctypes
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def export_errors(folder: Path) -> Path:
    """错误包含上下文，过滤常见令牌和 UID；不包含任何原配置。"""
    path = folder.parent / (folder.name + '-错误诊断.zip')
    def redact(text):
        text = re.sub(r'(?i)((?:token|api[_-]?key|password|secret|authorization)["\s:=]+)[^\s,;"}]+', r'\1[已隐藏]', text)
        return re.sub(r'(?<!\d)\d{9}(?!\d)', '[UID已隐藏]', text)
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for name in ['summary.json', 'errors.log', 'warnings.log']:
            file = folder / name
            if file.exists():
                z.writestr(name, redact(file.read_text(encoding='utf-8')))
        lines = (folder / 'combined.log').read_text(encoding='utf-8').splitlines()
        selected = set()
        for index, line in enumerate(lines):
            if '[ERROR]' in line:
                selected.update(range(max(0, index - 20), min(len(lines), index + 25)))
        if not selected:
            selected.update(range(max(0, len(lines) - 100), len(lines)))
        z.writestr('context.log', redact('\n'.join(lines[i] for i in sorted(selected))))
        z.writestr('说明.txt', '这是管理器筛选的错误、警告及前后文，不包含配置文件。自动隐藏可能不完整，发送前请自行检查。原始完整日志保留在本机 raw 文件夹。')
    return path

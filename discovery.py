"""有范围的本机发现：运行中程序、安装记录、常见目录和用户选择的位置。"""
from __future__ import annotations
from datetime import datetime
import ctypes
import json
import os
from pathlib import Path
import subprocess

import psutil
import yaml

EXECUTABLES = {
    'bettergi': ('BetterGI.exe',), 'march': ('m7a.exe',),
    'zzz': ('OneDragon-RuntimeLauncher.exe', 'OneDragon-Launcher.exe'),
    'genshin': ('YuanShen.exe', 'GenshinImpact.exe'), 'starrail': ('StarRail.exe',),
    'zenless': ('ZenlessZoneZero.exe',),
}
DISPLAY = {'bettergi': 'BetterGI', 'march': '三月七小助手', 'zzz': '绝区零一条龙',
           'genshin': '原神', 'starrail': '星穹铁道', 'zenless': '绝区零'}
SKIP = {'windows', '$recycle.bin', 'system volume information', '.git', '.venv',
        '.runtime', '_internal', 'node_modules', 'webview2data', 'cache', 'log', 'logs', 'assets',
        'repos', 'user', 'userdata', '3rdparty', 'libraries', 'src', 'plugins', 'docs',
        'build', 'build-v2', 'build-v21', 'release-v2', 'release-v21'}


def device_tag() -> str:
    import hashlib
    import platform
    return hashlib.sha256(platform.node().encode('utf-8')).hexdigest()[:16]


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding='utf-8-sig'))
    except (ValueError, OSError):
        return {}


def read_yaml(path: Path):
    try:
        data = yaml.safe_load(path.read_text(encoding='utf-8-sig'))
        return data if isinstance(data, dict) else {}
    except (yaml.YAMLError, OSError):
        return {}


def bgi_catalog(exe: str) -> dict:
    root = Path(exe).parent
    settings = read_json(root / 'User' / 'config.json')
    result = {'selected': settings.get('selectedOneDragonFlowConfigName', ''), 'onedragon': [], 'groups': []}
    for folder, key in [('OneDragon', 'onedragon'), ('ScriptGroup', 'groups')]:
        for file in sorted((root / 'User' / folder).glob('*.json')):
            data = read_json(file)
            if not data:
                continue
            name = data.get('Name', data.get('name', file.stem))
            if not isinstance(name, str):
                continue
            if key == 'onedragon':
                definitions = data.get('TaskDefinitions', {})
                enabled = data.get('TaskEnabledList', {})
                tasks = [str(definitions.get(i, i)) for i in data.get('TaskOrder', [])
                         if enabled.get(i, False)] if isinstance(definitions, dict) else []
            else:
                tasks = [str(x.get('name', x.get('Name', '未命名脚本'))) for x in data.get('projects', data.get('Projects', []))
                         if isinstance(x, dict) and x.get('status', x.get('Status', 'Enabled')) not in ('Disabled', '禁用', 1)
                         and x.get('enabled', x.get('Enabled', True))]
            result[key].append({'name': name, 'tasks': tasks, 'count': len(tasks), 'ready': bool(tasks)})
    return result


def march_status(exe: str) -> dict:
    try:
        env = os.environ.copy()
        for key in list(env):
            if key.startswith('_PYI') or key == '_MEIPASS2':
                env.pop(key)
        env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
        raw = subprocess.run([exe, '--status'], cwd=str(Path(exe).parent), capture_output=True,
                             timeout=15, creationflags=0x08000000, env=env)
        state = json.loads(raw.stdout.decode('utf-8-sig'))
        accounts = state.get('accounts', {})
        return {'version': state.get('version'), 'game_path': state.get('game_path', ''),
                'effective': accounts.get('effective', False), 'first_run_completed': state.get('first_run_completed', False),
                'accounts': [{'name': x.get('name', ''), 'uid': x.get('uid', ''),
                              'rotate': x.get('rotate', False), 'issue': x.get('issue')}
                             for x in accounts.get('list', [])], 'error': ''}
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return {'accounts': [], 'effective': False, 'error': f'状态查询失败：{exc}'}


def zzz_status(exe: str) -> dict:
    root = Path(exe).parent
    common = read_yaml(root / 'config' / 'one_dragon.yml')
    instances = []
    for entry in common.get('instance_list', []):
        try:
            idx = int(entry['idx'])
        except (KeyError, ValueError, TypeError):
            continue
        folder = root / 'config' / f'{idx:02d}'
        account = read_yaml(folder / 'game_account.yml')
        group = read_yaml(folder / 'one_dragon' / '_group.yml')
        plan = read_yaml(folder / 'one_dragon' / 'charge_plan.yml')
        path = account.get('game_path', '')
        instances.append({'idx': idx, 'name': str(entry.get('name', f'账号{idx:02d}')),
                          'game_path': path, 'game_region': account.get('game_region', 'cn'),
                          'apps': [x['app_id'] for x in group.get('app_list', []) if x.get('enabled')],
                          'has_power_plan': bool(plan.get('plan_list')), 'ready': bool(path and Path(path).is_file())})
    return {'instances': instances}


def common_roots(config: dict) -> list[tuple[Path, int, str]]:
    result = []
    for key in EXECUTABLES:
        if config.get(key) and Path(config[key]).is_file():
            result.append((Path(config[key]).parent, 1, '现有设置'))
    try:
        for process in psutil.process_iter(['exe']):
            path = process.info.get('exe')
            if path and (Path(path).name.lower() in {x.lower() for names in EXECUTABLES.values() for x in names}
                         or Path(path).name in ('March7th Launcher.exe', 'launcher.exe', 'HYP.exe')):
                result.append((Path(path).parent, 2, '正在运行'))
    except psutil.Error:
        pass
    install_file = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'March7thAssistant' / 'installs.json'
    installs = read_json(install_file)
    entries = installs if isinstance(installs, list) else installs.get('installs', []) if isinstance(installs, dict) else []
    for entry in entries:
        path = entry.get('install_dir', entry.get('path', '')) if isinstance(entry, dict) else entry
        if isinstance(path, str) and path:
            result.append((Path(path), 1, '三月七安装记录'))
    try:
        import winreg
        for hive in [winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE]:
            for branch in [r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall', r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall']:
                try:
                    with winreg.OpenKey(hive, branch) as parent:
                        for number in range(winreg.QueryInfoKey(parent)[0]):
                            try:
                                with winreg.OpenKey(parent, winreg.EnumKey(parent, number)) as entry:
                                    title = str(winreg.QueryValueEx(entry, 'DisplayName')[0]).lower()
                                    if any(word in title for word in ['bettergi', 'march7th', '一条龙', '米哈游', 'hoyoplay', '原神', 'star rail', 'zenless']):
                                        try:
                                            location = winreg.QueryValueEx(entry, 'InstallLocation')[0]
                                        except OSError:
                                            location = str(winreg.QueryValueEx(entry, 'DisplayIcon')[0]).split(',')[0].strip('"')
                                            location = str(Path(location).parent)
                                        if location:
                                            result.append((Path(location), 4, '系统安装记录'))
                            except OSError:
                                continue
                except OSError:
                    continue
    except ImportError:
        pass
    drives = []
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    for i in range(26):
        if mask & (1 << i):
            path = Path(chr(65+i) + ':\\')
            if ctypes.windll.kernel32.GetDriveTypeW(str(path)) == 3:
                drives.append(path)
    # 只枚举磁盘顶层，以及名称明确相关的容器；不递归遍历整个磁盘。
    for drive in drives:
        try:
            for child in drive.iterdir():
                if child.is_dir() and any(word in child.name.lower() for word in ['game', '游戏', 'better', 'march7', 'zenless', 'mihoyo', '米哈游', 'hoyoplay']):
                    result.append((child, 4, '常见安装位置'))
        except OSError:
            continue
    for env_key in ['ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA']:
        if os.environ.get(env_key):
            parent = Path(os.environ[env_key])
            for name in ['BetterGI', 'March7thAssistant', 'ZenlessZoneZero-OneDragon', 'miHoYo Launcher', 'HoYoPlay', 'Programs/BetterGI']:
                result.append((parent / name, 4, '常见安装位置'))
    result.append((Path.home() / 'Desktop', 2, '桌面目录'))
    return result


def scan(config: dict, extra_roots: list[str] | None = None) -> dict:
    found = {key: [] for key in EXECUTABLES}
    roots = common_roots(config)
    roots += [(Path(x), 5, '手动选择位置') for x in (extra_roots or [])]
    seen = set()
    visited = 0
    for folder, depth, source in roots:
        pending = [(folder, depth)]
        while pending and visited < 7000:
            current, remaining = pending.pop()
            token = os.path.normcase(os.path.abspath(current))
            if (token, remaining) in seen or not current.is_dir():
                continue
            seen.add((token, remaining))
            visited += 1
            for key, names in EXECUTABLES.items():
                for name in names:
                    candidate = current / name
                    if candidate.is_file() and not any(x['path'].lower() == str(candidate).lower() for x in found[key]):
                        found[key].append({'path': str(candidate), 'source': source})
            if remaining > 0:
                try:
                    pending += [(p, remaining-1) for p in current.iterdir() if p.is_dir() and p.name.lower() not in SKIP and not p.is_symlink()]
                except OSError:
                    continue
    chosen = {key: items[0]['path'] for key, items in found.items() if items}
    catalog = bgi_catalog(chosen['bettergi']) if 'bettergi' in chosen else {'selected': '', 'onedragon': [], 'groups': []}
    march = march_status(chosen['march']) if 'march' in chosen else {'accounts': [], 'effective': False}
    zzz = zzz_status(chosen['zzz']) if 'zzz' in chosen else {'instances': []}
    hints = {'genshin': read_json(Path(chosen['bettergi']).parent / 'User/config.json').get('genshinStartConfig', {}).get('installPath') if 'bettergi' in chosen else '',
             'starrail': march.get('game_path', ''), 'zenless': next((x['game_path'] for x in zzz['instances'] if x['ready']), '')}
    for key, path in hints.items():
        if path and Path(path).is_file():
            if not any(x['path'].lower() == path.lower() for x in found[key]):
                found[key].insert(0, {'path': path, 'source': '助手已保存的游戏路径'})
            chosen[key] = path
    return {'created': datetime.now().astimezone().isoformat(), 'paths': found, 'chosen': chosen,
            'bettergi': catalog, 'march': march, 'zzz': zzz, 'visited': visited,
            'limited': visited >= 7000}


def suggested_settings(config: dict, report: dict) -> dict:
    from copy import deepcopy
    result = deepcopy(config)
    result.update(report['chosen'])
    catalog = report['bettergi']
    daily_names = [x['name'] for x in catalog['onedragon']]
    if result.get('daily_name') not in daily_names:
        result['daily_name'] = catalog['selected'] if catalog['selected'] in daily_names else daily_names[0] if len(daily_names) == 1 else ''
    groups = [x['name'] for x in catalog['groups']]
    if result.get('long_kind') == '配置组' and result.get('long_name') not in groups:
        result['long_name'] = groups[0] if len(groups) == 1 else ''
    result['march_account'] = 'all'
    return result

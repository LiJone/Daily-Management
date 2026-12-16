"""绝区零基础日常模板：预览、备份、原子写入与有冲突检查的还原。"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
from datetime import datetime
import uuid

import yaml
import platform_win as win
from discovery import read_yaml

BASE_APPS = [('email', '领取邮件'), ('daily_signin', '每日签到'), ('random_play', '录像店营业'),
             ('coffee', '咖啡店'), ('engagement_reward', '活跃度奖励'), ('city_fund', '丽都城募')]
REGIONS = {'国服': 'cn', 'B服': 'cn_b', '亚服': 'asia', '美服': 'us', '欧服': 'eu', '港澳台服': 'twhkmo'}


def digest(data: bytes | None) -> str | None:
    return hashlib.sha256(data).hexdigest() if data is not None else None


def target_file(root: Path, relative: str) -> Path:
    root = root.resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root / 'config') or path.suffix != '.yml':
        raise ValueError('配置路径超出所选助手目录')
    return path


def make_zzz_plan(exe: str, game: str, instance: str = '1', region: str = 'cn') -> dict:
    if not Path(exe).is_file() or not Path(game).is_file():
        raise ValueError('请先识别或选择绝区零助手和游戏本体路径')
    if Path(game).name.lower() != 'zenlesszonezero.exe':
        raise ValueError('游戏路径应指向 ZenlessZoneZero.exe')
    if not instance.isdigit() or not 1 <= int(instance) <= 99:
        raise ValueError('基础日常模板每次只配置一个实例，请选择一个账号')
    root = Path(exe).parent.resolve()
    schema = root / 'src/one_dragon/base/config/game_account_config.py'
    if not schema.is_file():
        raise ValueError('当前助手目录缺少可识别的账号配置定义，请使用原助手设置')
    prefix = f'config/{int(instance):02d}'
    changes = []
    snapshots = {}
    def read_config(relative):
        path = target_file(root, relative)
        if not path.exists():
            return {}
        try:
            data = yaml.safe_load(path.read_text(encoding='utf-8-sig'))
            if data is not None and not isinstance(data, dict):
                raise ValueError('配置不是对象')
            return data or {}
        except (ValueError, yaml.YAMLError) as exc:
            raise ValueError(f'无法识别已有配置 {relative}，请先在原助手检查：{exc}') from exc
    def add(relative, data):
        path = target_file(root, relative)
        old = path.read_bytes() if path.exists() else None
        snapshots[relative] = digest(old)
        new = yaml.safe_dump(data, allow_unicode=True, sort_keys=False).encode('utf-8')
        if old != new:
            changes.append({'relative': relative, 'before': old, 'after': new})
    account = read_config(prefix + '/game_account.yml')
    account.update({'game_path': game, 'game_region': region})
    account.setdefault('game_language', 'cn')
    add(prefix + '/game_account.yml', account)
    group = read_config(prefix + '/one_dragon/_group.yml')
    existing = group.get('app_list', [])
    base = {name for name, _ in BASE_APPS}
    apps = [{'app_id': name, 'enabled': True} for name, _ in BASE_APPS]
    for item in existing:
        if item.get('app_id') not in base:
            apps.append({**item, 'enabled': False})
    group['app_list'] = apps
    add(prefix + '/one_dragon/_group.yml', group)
    # 基础模板不执行刷本，包括咖啡后隐式接续刷本。
    coffee = read_config(prefix + '/one_dragon/coffee.yml')
    coffee['run_charge_plan_afterwards'] = False
    add(prefix + '/one_dragon/coffee.yml', coffee)
    common = read_config('config/one_dragon.yml')
    entries = common.get('instance_list', [])
    if not any(int(item.get('idx', 0)) == int(instance) for item in entries):
        entries.append({'idx': int(instance), 'name': f'账号{int(instance):02d}', 'active': not bool(entries),
                        'active_in_od': True, 'force_login_before_run': False})
        common['instance_list'] = entries
        add('config/one_dragon.yml', common)
    return {'root': str(root), 'exe': exe, 'game': game, 'instance': instance, 'region': region,
            'description': [title for _, title in BASE_APPS], 'changes': changes, 'snapshots': snapshots}


def assert_stopped(exe: str, game: str):
    if win.processes([exe, game]):
        raise RuntimeError('请先关闭绝区零助手和游戏，再应用或还原配置')


def atomic_bytes(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def apply_plan(plan: dict, backup_home: Path) -> Path:
    assert_stopped(plan['exe'], plan['game'])
    root = Path(plan['root'])
    for item in plan['changes']:
        path = target_file(root, item['relative'])
        now = path.read_bytes() if path.exists() else None
        if digest(now) != digest(item['before']):
            raise RuntimeError('预览后助手配置发生变化，请重新生成预览')
    backup = backup_home / (datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6])
    backup.mkdir(parents=True)
    manifest = {'root': str(root), 'exe': plan['exe'], 'game': plan['game'], 'state': 'prepared', 'files': []}
    for item in plan['changes']:
        if item['before'] is not None:
            saved = backup / item['relative']
            saved.parent.mkdir(parents=True, exist_ok=True)
            saved.write_bytes(item['before'])
        manifest['files'].append({'relative': item['relative'], 'existed': item['before'] is not None,
                                  'before_hash': digest(item['before']), 'after_hash': digest(item['after'])})
    atomic_bytes(backup / 'manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf-8'))
    applied = []
    try:
        for item in plan['changes']:
            atomic_bytes(target_file(root, item['relative']), item['after'])
            applied.append(item)
    except Exception:
        for item in reversed(applied):
            path = target_file(root, item['relative'])
            if item['before'] is None:
                path.unlink(missing_ok=True)
            else:
                atomic_bytes(path, item['before'])
        raise
    manifest['state'] = 'applied'
    atomic_bytes(backup / 'manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf-8'))
    return backup


def restore_backup(backup: Path, exe: str) -> None:
    manifest = json.loads((backup / 'manifest.json').read_text(encoding='utf-8'))
    root = Path(exe).parent.resolve()
    if str(root) != manifest['root'] or manifest.get('state') != 'applied':
        raise ValueError('备份不属于当前助手，或已经还原')
    assert_stopped(exe, manifest['game'])
    for item in manifest['files']:
        path = target_file(root, item['relative'])
        now = path.read_bytes() if path.exists() else None
        if digest(now) != item['after_hash']:
            raise RuntimeError('助手配置已再次修改，暂不能自动还原；原文件仍在备份目录')
        if item['existed'] and digest((backup / item['relative']).read_bytes()) != item['before_hash']:
            raise RuntimeError('备份校验失败')
    for item in manifest['files']:
        path = target_file(root, item['relative'])
        if item['existed']:
            atomic_bytes(path, (backup / item['relative']).read_bytes())
        else:
            path.unlink(missing_ok=True)
    manifest['state'] = 'restored'
    atomic_bytes(backup / 'manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf-8'))

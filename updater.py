"""GitHub 稳定版更新：固定来源、版本比较、SHA256 验证，用户确认后安装。"""
import hashlib
import json
from pathlib import Path
import re
import urllib.request
import urllib.error
from urllib.parse import urlparse

from app_paths import VERSION


def version_tuple(value):
    match = re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)', value)
    if not match:
        raise ValueError('仅支持稳定版本号，例如 v2.2.1')
    return tuple(int(x) for x in match.groups())


def validate_repo(repo):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo):
        raise ValueError('仓库填写为 用户名/仓库名，不需要网址')
    return repo


def choose_release(repo, release):
    validate_repo(repo)
    if release.get('draft') or release.get('prerelease'):
        return None
    tag = release['tag_name']
    if version_tuple(tag) <= version_tuple(VERSION):
        return None
    name = f'DailyManager-Setup-{tag.lstrip("v")}.exe'
    asset = next((x for x in release.get('assets', []) if x.get('name') == name), None)
    if not asset:
        raise ValueError('新版本尚未提供对应 Windows 安装包')
    digest = asset.get('digest', '')
    if not re.fullmatch(r'sha256:[a-fA-F0-9]{64}', digest):
        raise ValueError('更新缺少 SHA256 校验信息，拒绝下载')
    url = asset['browser_download_url']
    parsed = urlparse(url)
    if parsed.scheme != 'https' or parsed.netloc != 'github.com' or not parsed.path.startswith(f'/{repo}/releases/download/{tag}/'):
        raise ValueError('更新下载地址与配置仓库不一致')
    return {'version': tag, 'name': name, 'url': url, 'sha256': digest[7:].lower(), 'notes': str(release.get('body', ''))[:1500]}


def check(repo):
    validate_repo(repo)
    request = urllib.request.Request(f'https://api.github.com/repos/{repo}/releases/latest',
        headers={'User-Agent': 'DailyManager/' + VERSION, 'Accept': 'application/vnd.github+json'})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            release = json.loads(response.read(2_000_000))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ValueError('仓库尚未发布正式版本，或仓库地址不可访问') from exc
        raise
    return choose_release(repo, release)


def download(info, folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    if Path(info['name']).name != info['name']:
        raise ValueError('非法更新文件名')
    target = folder / info['name']
    partial = target.with_suffix('.part')
    digest = hashlib.sha256()
    try:
        request = urllib.request.Request(info['url'], headers={'User-Agent': 'DailyManager/' + VERSION})
        with urllib.request.urlopen(request, timeout=30) as response, partial.open('wb') as output:
            if urlparse(response.url).scheme != 'https':
                raise ValueError('更新下载不允许降级到 HTTP')
            total = 0
            while chunk := response.read(1024 * 1024):
                total += len(chunk)
                if total > 512 * 1024 * 1024:
                    raise ValueError('更新包大小超过限制')
                digest.update(chunk)
                output.write(chunk)
        if digest.hexdigest() != info['sha256']:
            raise ValueError('更新包校验失败，请重新下载')
        partial.replace(target)
        return target
    finally:
        partial.unlink(missing_ok=True)

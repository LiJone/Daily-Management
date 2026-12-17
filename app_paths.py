import os
from pathlib import Path
import shutil
import sys

VERSION = '2.2.4'
DEFAULT_REPOSITORY = 'LiJone/Daily-Management'
APP_DIR = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).parent
DATA_DIR = Path(os.environ.get('DAILY_MANAGER_DATA_DIR', str(Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'DailyGameManager')))


def prepare_data():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    # 仅首次从相邻旧版迁移，安装包本身不携带任何个人配置。
    if not (DATA_DIR / 'settings.json').exists() and (APP_DIR / 'settings.json').is_file():
        shutil.copy2(APP_DIR / 'settings.json', DATA_DIR / 'settings.json')
        for name in ['runs', 'config-backups']:
            if (APP_DIR / name).is_dir():
                shutil.copytree(APP_DIR / name, DATA_DIR / name, dirs_exist_ok=True)
    return DATA_DIR


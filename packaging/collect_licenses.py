"""将实际构建环境的运行依赖许可证复制到安装目录。"""
import importlib.metadata as metadata
from pathlib import Path
import shutil
import sys

target=Path('release-install/日常管家/licenses')
target.mkdir(parents=True,exist_ok=True)
for package in ['customtkinter','Pillow','psutil','PyYAML','darkdetect']:
    distribution=metadata.distribution(package)
    for index,file in enumerate(distribution.files or []):
        if 'license' in file.name.lower() or 'copying' in file.name.lower():
            source=distribution.locate_file(file)
            if source.is_file():
                shutil.copy2(source,target/(package+'-'+str(index)+'-'+file.name))
python_license=Path(sys.base_prefix)/'LICENSE.txt'
if python_license.exists():
    shutil.copy2(python_license,target/'Python-LICENSE.txt')

"""Windows 会话和进程控制；只处理明确路径及指定会话。"""
import ctypes as C
from ctypes import wintypes as W
import os
import subprocess
import time
from pathlib import Path

import psutil

HIDDEN = 0x08000000


def session_id(pid: int) -> int:
    value = W.DWORD()
    if not C.windll.kernel32.ProcessIdToSessionId(pid, C.byref(value)):
        raise C.WinError()
    return value.value


def child_session() -> int | None:
    value = W.DWORD(0xFFFFFFFF)
    if not C.windll.wtsapi32.WTSGetChildSessionId(C.byref(value)):
        return None
    return None if value.value == 0xFFFFFFFF else value.value


def processes(paths: list[str], session: int | None = None) -> list[psutil.Process]:
    expected = {os.path.normcase(os.path.abspath(x)) for x in paths if x}
    found = []
    for p in psutil.process_iter(['exe', 'pid']):
        try:
            if p.info['exe'] and os.path.normcase(p.info['exe']) in expected:
                if session is None or session_id(p.pid) == session:
                    found.append(p)
        except (psutil.Error, OSError):
            continue
    return found


def close_exact(paths: list[str], session: int, emit, force: bool = True) -> None:
    """先 WM_CLOSE，再对仍存活且创建时间一致的目标退出。"""
    targets = processes(paths, session)
    callback_type = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    pids = {p.pid for p in targets}

    @callback_type
    def close_window(hwnd, _):
        pid = W.DWORD()
        C.windll.user32.GetWindowThreadProcessId(hwnd, C.byref(pid))
        if pid.value in pids:
            C.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)
        return True

    C.windll.user32.EnumWindows(close_window, 0)
    _, alive = psutil.wait_procs(targets, timeout=8)
    if force:
        for p in alive:
            try:
                emit('WARNING', f'正常关闭未退出，结束本轮目标进程 {p.name()} (PID {p.pid})')
                p.kill()  # psutil 校验 PID 创建时间，避免 PID 复用
            except psutil.NoSuchProcess:
                pass
        _, alive = psutil.wait_procs(alive, timeout=8)
    if alive:
        raise RuntimeError('仍有目标进程没有退出，禁止进入下一个任务')


def launch_in_child(exe: str, args: list[str], target: int) -> int:
    """采用 BetterGI 同样的临时交互任务方式，将命令投递到已有分身会话。"""
    if target == session_id(os.getpid()) or child_session() != target:
        raise RuntimeError('目标不是当前 Windows 桌面分身，拒绝启动')
    peers = processes([exe], target)
    if not peers:
        raise RuntimeError('分身中尚未启动 BetterGI，请在其控制中心启动 BetterGI')
    import base64
    import json
    env = os.environ.copy()
    env['DAILY_CHILD_LAUNCH'] = json.dumps({'exe': exe, 'args': subprocess.list2cmdline(args),
                                           'cwd': str(Path(exe).parent), 'session': target})
    script = r'''
$ErrorActionPreference='Stop'
$p=$env:DAILY_CHILD_LAUNCH | ConvertFrom-Json
Add-Type 'using System;using System.Runtime.InteropServices;public class DailyChildNative{[DllImport("wtsapi32.dll")]public static extern bool WTSGetChildSessionId(out uint id);}'
$child=[uint32]0
if(![DailyChildNative]::WTSGetChildSessionId([ref]$child) -or $child -ne $p.session){throw 'Child session changed'}
$scheduler=New-Object -ComObject Schedule.Service
$scheduler.Connect()
$folder=$scheduler.GetFolder('\')
$name='DailyManager-ChildLaunch-'+[guid]::NewGuid().ToString('N')
$registered=$false
try {
 $task=$scheduler.NewTask(0)
 $task.RegistrationInfo.Description='日常管家：向已登录的 BetterGI 分身投递本轮命令；投递后立即删除'
 $task.Settings.Enabled=$true
 $task.Settings.Hidden=$true
 $task.Settings.AllowDemandStart=$true
 $task.Settings.DisallowStartIfOnBatteries=$false
 $task.Settings.StopIfGoingOnBatteries=$false
 $task.Settings.ExecutionTimeLimit='PT0S'
 $account=[Security.Principal.WindowsIdentity]::GetCurrent().Name
 $task.Principal.UserId=$account
 $task.Principal.LogonType=3
 $task.Principal.RunLevel=1
 $action=$task.Actions.Create(0)
 $action.Path=$p.exe
 $action.Arguments=$p.args
 $action.WorkingDirectory=$p.cwd
 $reg=$folder.RegisterTaskDefinition($name,$task,2,$account,$null,3,$null)
 $registered=$true
 $running=$reg.RunEx($null,4,[int]$p.session,$null)
 if(!$running){throw 'Task Scheduler did not accept the command'}
} finally {
 if($registered){$folder.DeleteTask($name,0)}
}
'''
    result = subprocess.run(['powershell.exe', '-NoProfile', '-EncodedCommand',
        base64.b64encode(script.encode('utf-16le')).decode()], env=env,
        capture_output=True, creationflags=HIDDEN, timeout=40)
    if result.returncode:
        raise RuntimeError('向分身投递任务失败：' + result.stderr.decode('utf-8', errors='replace'))
    return target


def request_twin_window(exe: str) -> None:
    """在 BetterGI 首页精确找到桌面分身卡片的打开按钮，不触碰系统设置或密码。"""
    peers = processes([exe], session_id(os.getpid()))
    if not peers:
        subprocess.Popen([exe], cwd=str(Path(exe).parent))
        time.sleep(5)
        peers = processes([exe], session_id(os.getpid()))
    if not peers:
        raise RuntimeError('BetterGI 未能启动')
    env = os.environ.copy()
    env['DAILY_BGI_PID'] = str(peers[0].pid)
    script = r'''
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$u=[System.Windows.Automation.AutomationElement]
$scope=[System.Windows.Automation.TreeScope]::Descendants
$pidCond=New-Object System.Windows.Automation.PropertyCondition($u::ProcessIdProperty,[int]$env:DAILY_BGI_PID)
$win=$u::RootElement.FindFirst([System.Windows.Automation.TreeScope]::Children,$pidCond)
if(!$win){exit 2}
$textCond=New-Object System.Windows.Automation.PropertyCondition($u::NameProperty,'BetterGI 桌面分身')
$text=$win.FindFirst($scope,$textCond)
if(!$text){exit 3}
$walker=[System.Windows.Automation.TreeWalker]::ControlViewWalker
$parent=$text
for($i=0;$i -lt 6;$i++){
 $parent=$walker.GetParent($parent)
 if(!$parent){break}
 $buttonCond=New-Object System.Windows.Automation.PropertyCondition($u::NameProperty,'打开')
 $buttons=$parent.FindAll($scope,$buttonCond)
 if($buttons.Count -eq 1){
  $pattern=$buttons[0].GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
  $pattern.Invoke()
  Start-Sleep -Milliseconds 1200
  $nameCond=New-Object System.Windows.Automation.PropertyCondition($u::NameProperty,'BetterGI 桌面分身')
  $twin=$u::RootElement.FindFirst([System.Windows.Automation.TreeScope]::Children,
    (New-Object System.Windows.Automation.AndCondition($pidCond,$nameCond)))
  if($twin){
   $idCond=New-Object System.Windows.Automation.PropertyCondition($u::AutomationIdProperty,'StartButton')
   $start=$twin.FindFirst($scope,$idCond)
   if($start -and $start.Current.IsEnabled){
    $invoke=$start.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
    $invoke.Invoke()
   }
  }
  exit 0
 }
}
exit 4
'''
    import base64
    result = subprocess.run(['powershell.exe', '-NoProfile', '-STA', '-EncodedCommand',
        base64.b64encode(script.encode('utf-16le')).decode()], env=env,
        capture_output=True, creationflags=HIDDEN, timeout=25)
    if result.returncode:
        raise RuntimeError('请打开 BetterGI 首页的“桌面分身”，点击启动并完成登录；管理器会等待连接')

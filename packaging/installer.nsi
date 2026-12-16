Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"
!ifndef VERSION
!define VERSION "2.2.1"
!endif
!ifndef PAYLOAD
!define PAYLOAD "..\release-install\日常管家"
!endif
Name "日常管家"
!ifdef TESTBUILD
OutFile "..\installers\DailyManager-Test-${VERSION}.exe"
!else
OutFile "..\installers\DailyManager-Setup-${VERSION}.exe"
!endif
InstallDir "$LOCALAPPDATA\Programs\DailyManager"
InstallDirRegKey HKCU "Software\DailyGameManager" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
Icon "..\assets\app.ico"
UninstallIcon "..\assets\app.ico"
!define MUI_ABORTWARNING
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "..\LICENSE"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"
VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=2052 "ProductName" "日常管家"
VIAddVersionKey /LANG=2052 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=2052 "FileDescription" "日常管家安装与更新程序"
VIAddVersionKey /LANG=2052 "LegalCopyright" "Daily Management contributors"
Function .onInit
  StrCpy $1 0
  retry:
  FindWindow $0 "" "日常管家 · Daily Manager"
  StrCmp $0 0 ready
  IntOp $1 $1 + 1
  IntCmp $1 10 busy
  Sleep 1000
  Goto retry
  busy:
  MessageBox MB_OK|MB_ICONEXCLAMATION "请先关闭日常管家再安装或更新。"
  Abort
  ready:
FunctionEnd
Function .onVerifyInstDir
  ${GetFileName} "$INSTDIR" $0
  StrCmp $0 "DailyManager" good
  Abort
  good:
FunctionEnd
Section "日常管家"
  SetOutPath "$INSTDIR"
  File /r "${PAYLOAD}\*.*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
!ifndef TESTBUILD
  CreateDirectory "$SMPROGRAMS\日常管家"
  CreateShortcut "$SMPROGRAMS\日常管家\日常管家.lnk" "$INSTDIR\日常管家.exe" "" "$INSTDIR\日常管家.exe" 0
  CreateShortcut "$SMPROGRAMS\日常管家\卸载.lnk" "$INSTDIR\Uninstall.exe"
  CreateShortcut "$DESKTOP\日常管家.lnk" "$INSTDIR\日常管家.exe" "" "$INSTDIR\日常管家.exe" 0
  WriteRegStr HKCU "Software\DailyGameManager" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\DailyGameManager" "DisplayName" "日常管家"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\DailyGameManager" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\DailyGameManager" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\DailyGameManager" "DisplayIcon" "$INSTDIR\日常管家.exe"
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\DailyGameManager" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\DailyGameManager" "NoRepair" 1
!endif
SectionEnd
Section "Uninstall"
  FindWindow $0 "" "日常管家 · Daily Manager"
  StrCmp $0 0 +3
  MessageBox MB_OK "请先关闭日常管家。"
  Abort
!ifndef TESTBUILD
  Delete "$DESKTOP\日常管家.lnk"
  Delete "$SMPROGRAMS\日常管家\日常管家.lnk"
  Delete "$SMPROGRAMS\日常管家\卸载.lnk"
  RMDir "$SMPROGRAMS\日常管家"
!endif
  Delete "$INSTDIR\日常管家.exe"
  Delete "$INSTDIR\Uninstall.exe"
  Delete "$INSTDIR\使用说明.md"
  Delete "$INSTDIR\LICENSE"
  Delete "$INSTDIR\THIRD_PARTY_NOTICES.md"
  RMDir /r "$INSTDIR\licenses"
  RMDir /r "$INSTDIR\_internal"
  RMDir "$INSTDIR"
!ifndef TESTBUILD
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\DailyGameManager"
  DeleteRegKey HKCU "Software\DailyGameManager"
!endif
  ; 设置、日志、配置备份位于用户数据目录，卸载时保留。
SectionEnd

Unicode true
ManifestDPIAware true
SetCompressor /SOLID lzma

!ifndef VERSION
  !error "Pass the version with /DVERSION=x.y.z"
!endif
!ifndef SOURCE_DIR
  !define SOURCE_DIR "..\dist\Subtitula"
!endif
!ifndef OUT_FILE
  !define OUT_FILE "..\dist\Subtitula-Setup-${VERSION}.exe"
!endif

!define APP_NAME "Subtitula"
!define APP_EXE "Subtitula.exe"
!define CLI_EXE "subtitula-cli.exe"
!define PATH_SCRIPT "path_env.ps1"
!define PUBLISHER "Kamerr Ezz"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Subtitula"
!define OLD_UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\YouTubeWhisperStudio"
!define LICENSE_FILE "..\LICENSE"

Name "${APP_NAME}"
OutFile "${OUT_FILE}"
InstallDir "$PROGRAMFILES64\${APP_NAME}"
RequestExecutionLevel admin
BrandingText "${APP_NAME} ${VERSION}"

VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=0 "ProductName" "${APP_NAME}"
VIAddVersionKey /LANG=0 "CompanyName" "${PUBLISHER}"
VIAddVersionKey /LANG=0 "FileDescription" "Instalador de ${APP_NAME}"
VIAddVersionKey /LANG=0 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=0 "ProductVersion" "${VERSION}"

!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"
!include "Sections.nsh"
!include "WinMessages.nsh"

!define MUI_ICON "app.ico"
!define MUI_UNICON "app.ico"
!define MUI_ABORTWARNING

!insertmacro MUI_PAGE_WELCOME
!if /FileExists "${LICENSE_FILE}"
  !insertmacro MUI_PAGE_LICENSE "${LICENSE_FILE}"
!endif
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES

!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "Ejecutar ${APP_NAME}"
!define MUI_FINISHPAGE_RUN_FUNCTION LaunchApp
!define MUI_FINISHPAGE_TEXT "${APP_NAME} se instaló correctamente.$\r$\n$\r$\nSe recomienda instalar FFmpeg (en una terminal: winget install Gyan.FFmpeg) para unir video y audio y mostrar el progreso real.$\r$\n$\r$\nUn controlador NVIDIA solo hace falta para usar la GPU; sin él la aplicación funciona con la CPU."
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "Spanish"

LangString SecMainName ${LANG_SPANISH} "${APP_NAME} (obligatorio)"
LangString SecPathName ${LANG_SPANISH} "Añadir subtitula-cli al PATH (terminal y agentes de IA)"
LangString PathFailed ${LANG_SPANISH} "No se pudo modificar el PATH del sistema; usa la ruta completa de subtitula-cli."
LangString SecDesktopName ${LANG_SPANISH} "Acceso directo en el escritorio"

; A 32-bit installer resolves $SYSDIR to SysWOW64, which is fine: HKLM\SYSTEM is not WOW64-redirected.
!macro RunPathEnv PREFIX ACTION
  nsExec::ExecToLog '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$INSTDIR\${PATH_SCRIPT}" -Action ${ACTION} -Dir "$INSTDIR"'
  Pop $0
  ${If} $0 != 0
    DetailPrint "$(PathFailed)"
  ${EndIf}
  SendMessage ${HWND_BROADCAST} ${WM_WININICHANGE} 0 "STR:Environment" /TIMEOUT=5000
!macroend

Function .onInit
  SetRegView 64
  ; 0.1.0 shipped as "YouTube Whisper Studio"; remove it so the user does not end up with two apps.
  ReadRegStr $0 HKLM "${OLD_UNINSTALL_KEY}" "InstallLocation"
  ${If} $0 != ""
  ${AndIf} ${FileExists} "$0\Uninstall.exe"
    ; _?= keeps the uninstaller in place so ExecWait really waits; /S makes it keep the user data.
    ExecWait '"$0\Uninstall.exe" /S _?=$0'
    Delete "$0\Uninstall.exe"
    RMDir "$0"
  ${EndIf}
  DeleteRegKey HKLM "${OLD_UNINSTALL_KEY}"
FunctionEnd

Function un.onInit
  SetRegView 64
FunctionEnd

Function LaunchApp
  ; Explorer starts the app with the user's normal rights instead of the installer's elevated token.
  Exec '"$WINDIR\explorer.exe" "$INSTDIR\${APP_EXE}"'
FunctionEnd

Section "!$(SecMainName)" SecMain
  SectionIn RO
  SetShellVarContext all
  SetOutPath "$INSTDIR"
  ; A previous version may ship different files; stale ones in _internal can shadow the new ones.
  RMDir /r "$INSTDIR\_internal"
  File /r "${SOURCE_DIR}\*.*"
  File "${PATH_SCRIPT}"

  WriteUninstaller "$INSTDIR\Uninstall.exe"

  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\Desinstalar ${APP_NAME}.lnk" "$INSTDIR\Uninstall.exe"

  WriteRegStr HKLM "${UNINSTALL_KEY}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKLM "${UNINSTALL_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "${UNINSTALL_KEY}" "Publisher" "${PUBLISHER}"
  WriteRegStr HKLM "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\${APP_EXE}"
  WriteRegStr HKLM "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKLM "${UNINSTALL_KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKLM "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKLM "${UNINSTALL_KEY}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKLM "${UNINSTALL_KEY}" "EstimatedSize" "$0"
SectionEnd

Section "$(SecPathName)" SecPath
  !insertmacro RunPathEnv "" Add
SectionEnd

Section /o "$(SecDesktopName)" SecDesktop
  SetShellVarContext all
  CreateShortcut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}"
SectionEnd

; Lets an upgrade turn the PATH entry off again.
Section "-PathCleanup"
  ${IfNot} ${SectionIsSelected} ${SecPath}
    !insertmacro RunPathEnv "" Remove
  ${EndIf}
SectionEnd

Section "Uninstall"
  SetShellVarContext all
  Delete "$DESKTOP\${APP_NAME}.lnk"
  RMDir /r "$SMPROGRAMS\${APP_NAME}"
  DeleteRegKey HKLM "${UNINSTALL_KEY}"

  MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "¿Eliminar también la configuración y los modelos descargados (%LOCALAPPDATA%\Subtitula)?" /SD IDNO IDNO keep_data
  RMDir /r "$LOCALAPPDATA\Subtitula"
  keep_data:

  ; $INSTDIR may be a folder the user chose, so only our own files are removed before the final RMDir.
  RMDir /r "$INSTDIR\_internal"
  !insertmacro RunPathEnv "" Remove
  Delete "$INSTDIR\${APP_EXE}"
  Delete "$INSTDIR\${CLI_EXE}"
  Delete "$INSTDIR\${PATH_SCRIPT}"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd

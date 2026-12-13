; Установщик Seasons Desktop (Inno Setup 6). Собирается из build.bat, версия берётся из version.py.
#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif

[Setup]
AppId={{8F3C1E52-6B1A-4E7B-9C0D-5A2D7E4B91C3}
AppName=Seasons Desktop
AppVersion={#MyAppVersion}
AppPublisher=Seasons
DefaultDirName={autopf}\Seasons Desktop
DefaultGroupName=Seasons Desktop
DisableProgramGroupPage=yes
; Установка для текущего пользователя: без запроса администратора, обновления проходят тихо
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=installer_out
OutputBaseFilename=SeasonsDesktop-Setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\SeasonsDesktop.exe
CloseApplications=force
CloseApplicationsFilter=SeasonsDesktop.exe
RestartApplications=no
#ifexist "icon.ico"
SetupIconFile=icon.ico
#endif

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "dist\SeasonsDesktop.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Seasons Desktop"; Filename: "{app}\SeasonsDesktop.exe"
Name: "{autodesktop}\Seasons Desktop"; Filename: "{app}\SeasonsDesktop.exe"; Tasks: desktopicon

[Run]
; обычная установка — галочка «Запустить»; тихое обновление из приложения — запускаем сразу
Filename: "{app}\SeasonsDesktop.exe"; Description: "{cm:LaunchProgram,Seasons Desktop}"; Flags: nowait postinstall skipifsilent
; через cmd с PYINSTALLER_RESET_ENVIRONMENT: новая версия не должна наследовать окружение старой (иначе «Failed to load Python DLL»)
Filename: "{cmd}"; Parameters: "/c set ""PYINSTALLER_RESET_ENVIRONMENT=1"" & set ""_MEIPASS2="" & set ""_PYI_APPLICATION_HOME_DIR="" & set ""_PYI_ARCHIVE_FILE="" & set ""_PYI_PARENT_PROCESS_LEVEL="" & set ""_PYI_SPLASH_IPC="" & start """" ""{app}\SeasonsDesktop.exe"""; Flags: nowait runhidden; Check: WizardSilent
; Настройки и плейлисты в %APPDATA%\SeasonsDesktop при удалении и обновлении не затрагиваются

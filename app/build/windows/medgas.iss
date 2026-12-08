; MedGas for Windows: one installer, no administrator rights, nothing else to install first.
; Built by .github/workflows/windows.yml (ISCC /DAppVersion=<version> /DStageDir=<assembled app> /DOutDir=<out>).
; Installs for the current user in %LOCALAPPDATA%\Programs\MedGas 2. Projects, packages, the API key and the update token
; live in %APPDATA%\MedGas 2 and are kept on upgrade and on uninstall.

#ifndef AppVersion
  #error AppVersion is required
#endif

[Setup]
AppId={{B3E0A6C4-7D52-4F1E-8A39-5C2D1E9F7B60}
AppName=MedGas 2
AppVersion={#AppVersion}
AppVerName=MedGas 2 {#AppVersion}
AppPublisher=MedGas
VersionInfoVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\MedGas 2
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
DisableWelcomePage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#OutDir}
OutputBaseFilename=MedGas2-Setup-{#AppVersion}-win-x64
SetupIconFile={#StageDir}\MedGas2.ico
UninstallDisplayIcon={app}\MedGas2.exe
UninstallDisplayName=MedGas 2
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no
ShowLanguageDialog=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "{#StageDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; an upgrade replaces the application folder entirely, so no file of an older version is left behind
Type: filesandordirs; Name: "{app}\resources\app"
Type: filesandordirs; Name: "{app}\resources\python"

[Icons]
Name: "{userprograms}\MedGas"; Filename: "{app}\MedGas2.exe"
Name: "{userdesktop}\MedGas"; Filename: "{app}\MedGas2.exe"; Tasks: desktopicon

[Run]
; The packages are installed here, with a progress line, so the first start opens ready to work.
Filename: "{app}\resources\python\python.exe"; Parameters: "-B ""{app}\resources\app\runner\first_install.py"" ""{app}\resources\bundles"" ""{userappdata}\MedGas 2\bundles"""; StatusMsg: "Preparing the MedGas engine (about one minute)..."; Flags: runhidden waituntilterminated
Filename: "{app}\MedGas2.exe"; Description: "Open MedGas"; Flags: nowait postinstall skipifsilent

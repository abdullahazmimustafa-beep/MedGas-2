; MedGas for Windows: one installer, no administrator rights, nothing else to install first.
; Built by .github/workflows/windows.yml (ISCC /DAppVersion=<version> /DStageDir=<assembled app> /DOutDir=<out>).
; Installs for the current user in %LOCALAPPDATA%\Programs\MedGas. Projects, packages, the API key and the update token
; live in %APPDATA%\MedGas and are kept on upgrade and on uninstall.

#ifndef AppVersion
  #error AppVersion is required
#endif

[Setup]
AppId={{6D1C2B7E-4A0F-4E59-9B1A-2F6E8C0D9A41}
AppName=MedGas
AppVersion={#AppVersion}
AppVerName=MedGas {#AppVersion}
AppPublisher=MedGas
VersionInfoVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\MedGas
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
DisableWelcomePage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#OutDir}
OutputBaseFilename=MedGas-Setup-{#AppVersion}-win-x64
SetupIconFile={#StageDir}\MedGas.ico
UninstallDisplayIcon={app}\MedGas.exe
UninstallDisplayName=MedGas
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
Name: "{userprograms}\MedGas"; Filename: "{app}\MedGas.exe"
Name: "{userdesktop}\MedGas"; Filename: "{app}\MedGas.exe"; Tasks: desktopicon

[Run]
; The packages are installed here, with a progress line, so the first start opens ready to work.
Filename: "{app}\resources\python\python.exe"; Parameters: "-B ""{app}\resources\app\runner\first_install.py"" ""{app}\resources\bundles"" ""{userappdata}\MedGas\bundles"""; StatusMsg: "Preparing the MedGas engine (about one minute)..."; Flags: runhidden waituntilterminated
Filename: "{app}\MedGas.exe"; Description: "Open MedGas"; Flags: nowait postinstall skipifsilent

; DeepPing single-file installer.
;
; Build with tools/build_installer.ps1, which stages the unpacked app and the
; optional DSH plugin tarball next to this script. The installer is per-user
; (no admin), creates Start Menu/optional desktop shortcuts, and can install the
; DSH bundle when DeepSeek Harness is present.

#ifndef MyAppVersion
  #define MyAppVersion "0.5.11"
#endif
#ifndef MyPluginVersion
  #define MyPluginVersion "0.1.14"
#endif

#define MyAppName "DeepPing"
#define MyAppExeName "lolping.exe"
#define MyAppPublisher "DeepPing contributors"
#define MyAppURL "https://github.com/sd5913/Just-another-DSH-tool---DeepPing"

[Setup]
AppId={{7D6E0F4A-6F0B-4C2B-9F6D-2A6B0F1C3E42}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={localappdata}\Programs\DeepPing
DefaultGroupName=DeepPing
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\release
OutputBaseFilename=DeepPing-Setup-{#MyAppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName} {#MyAppVersion}
SetupLogging=yes
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"; Flags: unchecked
Name: "dshplugin"; Description: "Install the optional DeepSeek Harness plugin"; GroupDescription: "DeepSeek Harness:"; Check: DshAvailable

[Files]
Source: "..\..\build\installer\stage\lolping\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\build\installer\stage\lolping-intents-{#MyPluginVersion}.tgz"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\build\installer\stage\install_dsh_plugin.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\DeepPing"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall DeepPing"; Filename: "{uninstallexe}"
Name: "{autodesktop}\DeepPing"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch DeepPing"; Flags: nowait postinstall skipifsilent

[Code]
var
  DshCliPath: string;

function FindDshCli(): string;
var
  Candidate: string;
begin
  Result := '';
  Candidate := ExpandConstant('{localappdata}\Programs\DeepSeek Harness\resources\runtime\cli\bin\dsh.cmd');
  if FileExists(Candidate) then
  begin
    Result := Candidate;
    exit;
  end;
  Candidate := ExpandConstant('{localappdata}\Programs\DeepSeek Harness\resources\runtime\cli\bin\dsh.exe');
  if FileExists(Candidate) then
  begin
    Result := Candidate;
    exit;
  end;
  Candidate := ExpandConstant('{pf}\DeepSeek Harness\resources\runtime\cli\bin\dsh.cmd');
  if FileExists(Candidate) then
    Result := Candidate;
end;

function PluginCacheDir(): string;
var
  Home: string;
begin
  Home := GetEnv('DSH_HOME');
  if Home = '' then
    Home := ExpandConstant('{userprofile}\.dsh');
  Result := AddBackslash(Home) + 'plugin-packages';
end;

function DshAvailable(): Boolean;
begin
  Result := DshCliPath <> '';
end;

function InitializeSetup(): Boolean;
begin
  DshCliPath := FindDshCli();
  Result := True;
end;

procedure InstallDshPlugin();
var
  SourceTarball: string;
  CacheDir: string;
  Tarball: string;
  Parameters: string;
  ResultCode: Integer;
begin
  if not WizardIsTaskSelected('dshplugin') then
    exit;
  if DshCliPath = '' then
    exit;

  SourceTarball := ExpandConstant('{app}\lolping-intents-{#MyPluginVersion}.tgz');
  if not FileExists(SourceTarball) then
  begin
    SuppressibleMsgBox('The DSH plugin package is missing from the install folder.', mbError, MB_OK, MB_OK);
    exit;
  end;

  // Keep the tarball outside the app folder: the DSH profile stores a file:
  // dependency to it, so it must survive an app uninstall.
  CacheDir := PluginCacheDir();
  ForceDirectories(CacheDir);
  Tarball := AddBackslash(CacheDir) + 'lolping-intents-{#MyPluginVersion}.tgz';
  if not CopyFile(SourceTarball, Tarball, False) then
    Tarball := SourceTarball;

  Parameters := Format('/c ""%s" plugin --profile desktop add "%s""', [DshCliPath, Tarball]);
  if (not Exec(ExpandConstant('{cmd}'), Parameters, '', SW_HIDE, ewWaitUntilTerminated, ResultCode))
     or (ResultCode <> 0) then
  begin
    SuppressibleMsgBox(
      'DeepPing is installed, but the DSH plugin could not be installed automatically.' + #13#10 +
      'You can install it later with:' + #13#10 + #13#10 +
      '"' + DshCliPath + '" plugin --profile desktop add "' + Tarball + '"' + #13#10 + #13#10 +
      'or run install_dsh_plugin.ps1 from the DeepPing folder after closing DSH.',
      mbInformation, MB_OK, MB_OK);
  end
  else
  begin
    SuppressibleMsgBox(
      'The optional DSH plugin was installed.' + #13#10 +
      'Restart DeepSeek Harness so the bundle loads, then ping once to test the follow-up.',
      mbInformation, MB_OK, MB_OK);
  end;
end;


procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    InstallDshPlugin();
end;

; DeepPing single-file installer.
;
; Build with tools/build_installer.ps1, which stages the unpacked app, the
; unpacked DSH bundle and the plugin tarball. The installer is per-user (no
; admin), creates Start Menu shortcuts, and installs the optional DSH bundle
; offline - no dsh CLI and no pnpm resolution.

#ifndef MyAppVersion
  #define MyAppVersion "0.5.15"
#endif
#ifndef MyPluginVersion
  #define MyPluginVersion "0.1.14"
#endif

#define MyAppName "DeepPing"
#define MyAppExeName "DeepPing.exe"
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
Source: "..\..\build\installer\stage\DeepPing\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\build\installer\stage\plugin\*"; DestDir: "{app}\plugin"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\build\installer\stage\lolping-intents-{#MyPluginVersion}.tgz"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\build\installer\stage\install_dsh_plugin.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\build\installer\stage\install_offline_plugin.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\DeepPing"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall DeepPing"; Filename: "{uninstallexe}"
Name: "{autodesktop}\DeepPing"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch DeepPing"; Flags: nowait postinstall skipifsilent

[Code]
function DshHome(): string;
var
  EnvHome: string;
begin
  EnvHome := GetEnv('DSH_HOME');
  if EnvHome <> '' then
    Result := EnvHome
  else
    Result := ExpandConstant('{userprofile}\.dsh');
end;

function HasProfileManifest(ProfileDir: string): Boolean;
begin
  Result := FileExists(AddBackslash(ProfileDir) + 'package.json');
end;

function DshProfileDir(): string;
var
  ProfilesDir: string;
  Candidate: string;
  FindRec: TFindRec;
begin
  Result := '';
  ProfilesDir := AddBackslash(DshHome()) + 'profiles';
  Candidate := AddBackslash(ProfilesDir) + 'desktop';
  if HasProfileManifest(Candidate) then
  begin
    Result := Candidate;
    exit;
  end;
  if FindFirst(AddBackslash(ProfilesDir) + '*', FindRec) then
  begin
    try
      repeat
        if (FindRec.Attributes and FILE_ATTRIBUTE_DIRECTORY) <> 0 then
        begin
          Candidate := AddBackslash(ProfilesDir) + FindRec.Name;
          if HasProfileManifest(Candidate) then
          begin
            Result := Candidate;
            exit;
          end;
        end;
      until not FindNext(FindRec);
    finally
      FindClose(FindRec);
    end;
  end;
end;

function DshAvailable(): Boolean;
begin
  Result := DshProfileDir() <> '';
end;

procedure InstallDshPlugin();
var
  SourceTarball: string;
  CacheDir: string;
  Tarball: string;
  Script: string;
  Parameters: string;
  ResultCode: Integer;
begin
  if not WizardIsTaskSelected('dshplugin') then
    exit;
  if DshProfileDir() = '' then
    exit;

  SourceTarball := ExpandConstant('{app}\lolping-intents-{#MyPluginVersion}.tgz');
  if not FileExists(SourceTarball) then
  begin
    SuppressibleMsgBox('The DSH plugin package is missing from the install folder.', mbError, MB_OK, MB_OK);
    exit;
  end;

  // Keep the tarball outside the app folder: the DSH profile stores a file:
  // dependency to it, so it must survive an app uninstall.
  CacheDir := AddBackslash(DshHome()) + 'plugin-packages';
  ForceDirectories(CacheDir);
  Tarball := AddBackslash(CacheDir) + 'lolping-intents-{#MyPluginVersion}.tgz';
  if not CopyFile(SourceTarball, Tarball, False) then
    Tarball := SourceTarball;

  Script := ExpandConstant('{app}\install_offline_plugin.ps1');
  Parameters := '-NoProfile -ExecutionPolicy Bypass -File "' + Script +
    '" -BundleDir "' + ExpandConstant('{app}\plugin') +
    '" -Tarball "' + Tarball + '" -Force';
  if (not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Parameters, '', SW_HIDE, ewWaitUntilTerminated, ResultCode))
     or (ResultCode <> 0) then
  begin
    SuppressibleMsgBox(
      'DeepPing is installed, but the DSH plugin could not be installed automatically.' + #13#10 +
      'Close DeepSeek Harness completely and run:' + #13#10 + #13#10 +
      '"' + Script + '"' + #13#10 + #13#10 +
      'or use install_dsh_plugin.ps1 from the DeepPing folder.',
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

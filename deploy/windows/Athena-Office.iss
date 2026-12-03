#define AppName "Athena Office"
#define AppVersion "2.0.0"
#define Repo "..\.."

[Setup]
AppId={{DF174B1D-5CC8-44E8-880E-B7CE03CAAD17}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Project Athena
DefaultDirName={localappdata}\Programs\Athena Office
DefaultGroupName=Athena Office
PrivilegesRequired=lowest
SetupArchitecture=x64
ArchitecturesAllowed=x64compatible
MinVersion=10.0.17763
WizardStyle=modern
DisableProgramGroupPage=auto
AllowNoIcons=yes
Compression=none
OutputDir={#Repo}\dist
OutputBaseFilename=Athena-Office-Setup-Windows-x64
UninstallDisplayName=Athena Office
SetupLogging=yes

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; Flags: unchecked

[Files]
Source: "{#Repo}\app\*.py"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "{#Repo}\app\*.js"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "{#Repo}\companion\*.py"; DestDir: "{app}\companion"; Flags: ignoreversion
Source: "{#Repo}\assistant_identity.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Repo}\requirements*.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Repo}\Start-Athena*.cmd"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Repo}\docs\OFFICE.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "{#Repo}\docs\AUTONOMY_BACKLOG.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "{#Repo}\dist\windows-x64\wheels\*.whl"; DestDir: "{app}\runtime\wheels"; Flags: ignoreversion
Source: "{#Repo}\dist\windows-x64\python-3.12.10-amd64.exe"; DestDir: "{app}\runtime"; Flags: ignoreversion
Source: "{#Repo}\dist\windows-x64\vc_redist.x64.exe"; DestDir: "{app}\runtime"; Flags: ignoreversion
Source: "{#Repo}\models\Phi-3-mini-4k-instruct-q4.gguf"; DestDir: "{app}\models"; Flags: ignoreversion
Source: "{#Repo}\models\Phi-3-LICENSE"; DestDir: "{app}\models"; Flags: ignoreversion
Source: "{#Repo}\models\piper\en_US-hifi_tts_92-medium.onnx"; DestDir: "{app}\models\piper"; Flags: ignoreversion
Source: "{#Repo}\models\piper\en_US-hifi_tts_92-medium.onnx.json"; DestDir: "{app}\models\piper"; Flags: ignoreversion
Source: "{#Repo}\models\piper\MODEL_CARD"; DestDir: "{app}\models\piper"; Flags: ignoreversion

[Icons]
Name: "{group}\Jira Quick Connect"; Filename: "{app}\.venv\Scripts\pythonw.exe"; Parameters: "-m app.jira_quick_connect"; WorkingDir: "{app}"
Name: "{group}\Athena Office"; Filename: "{app}\Start-Athena.cmd"; Parameters: "--installed"; WorkingDir: "{app}"
Name: "{group}\Athena Desktop Companion"; Filename: "{app}\Start-Athena-Companion.cmd"; WorkingDir: "{app}"
Name: "{autodesktop}\Athena Office"; Filename: "{app}\Start-Athena.cmd"; Parameters: "--installed"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\Start-Athena.cmd"; Parameters: "--installed"; WorkingDir: "{app}"; Description: "Open Athena Office"; Flags: postinstall shellexec nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\.venv"

[Code]
const
  PythonRegPath = 'Software\Python\PythonCore\3.12\InstallPath';

function SuitablePython(const Filename: String): Boolean;
var
  ExitCode: Integer;
begin
  Result := False;
  if FileExists(Filename) then
    Result := Exec(Filename,
      '-I -c "import sys, sysconfig, tkinter; sys.exit(sys.version_info[:2] != (3, 12) or sysconfig.get_platform() != ''win-amd64'')"',
      '', SW_HIDE, ewWaitUntilTerminated, ExitCode) and (ExitCode = 0);
end;

procedure RunChecked(const Filename, Parameters, Operation: String);
var
  ExitCode: Integer;
begin
  if not ExecAndLogOutput(Filename, Parameters, ExpandConstant('{app}'), SW_HIDE,
    ewWaitUntilTerminated, ExitCode, nil) then
    RaiseException(Operation + ' could not start. Windows error ' + IntToStr(ExitCode) + '.');
  if ExitCode <> 0 then
    RaiseException(Operation + ' failed (exit code ' + IntToStr(ExitCode) + '). See the setup log for details.');
end;

function GetPython: String;
var
  Candidate, RuntimeDir, Installer: String;
begin
  if RegQueryStringValue(HKCU, PythonRegPath, 'ExecutablePath', Candidate) and SuitablePython(Candidate) then
  begin
    Result := Candidate;
    Exit;
  end;
  if RegQueryStringValue(HKLM64, PythonRegPath, 'ExecutablePath', Candidate) and SuitablePython(Candidate) then
  begin
    Result := Candidate;
    Exit;
  end;
  RuntimeDir := ExpandConstant('{localappdata}\Programs\Python\Athena312');
  Candidate := RuntimeDir + '\python.exe';
  if not SuitablePython(Candidate) then
  begin
    Installer := ExpandConstant('{app}\runtime\python-3.12.10-amd64.exe');
    RunChecked(Installer,
      '/quiet InstallAllUsers=0 PrependPath=0 Include_launcher=0 Include_tcltk=1 Include_pip=1 Include_test=0 TargetDir=' + AddQuotes(RuntimeDir),
      'Bundled Python installation');
  end;
  if not SuitablePython(Candidate) then
    RaiseException('The bundled Python installation did not supply a working Python 3.12 x64 runtime.');
  Result := Candidate;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Venv, PythonExe: String;
  ExitCode: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    WizardForm.StatusLabel.Caption := 'Preparing the Athena runtime. This may take a minute.';
    Venv := ExpandConstant('{app}\.venv');
    PythonExe := Venv + '\Scripts\python.exe';
    if not SuitablePython(PythonExe) then
      RunChecked(GetPython, '-m venv ' + AddQuotes(Venv), 'Creating the Athena Python environment');
    RunChecked(PythonExe,
      '-m pip install --disable-pip-version-check --no-index --find-links ' +
      AddQuotes(ExpandConstant('{app}\runtime\wheels')) + ' -r ' + AddQuotes(ExpandConstant('{app}\requirements.txt')),
      'Installing Athena dependencies');
    RunChecked(PythonExe, '-m pip check', 'Checking Athena dependencies');
    if not WizardSilent then
    begin
      WizardForm.StatusLabel.Caption := 'Jira Quick Connect is optional.';
      if not Exec(Venv + '\Scripts\pythonw.exe', '-m app.jira_quick_connect',
        ExpandConstant('{app}'), SW_SHOW, ewWaitUntilTerminated, ExitCode) then
        Log('Jira Quick Connect could not be opened.');
    end;
  end;
end;

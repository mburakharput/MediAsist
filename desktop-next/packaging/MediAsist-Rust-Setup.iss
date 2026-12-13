#ifndef AppVersion
#define AppVersion "0.1.0"
#endif
#ifndef DistDir
#define DistDir "..\release\dist"
#endif
#ifndef OutDir
#define OutDir "..\release"
#endif
#define AppDisplayVersion AppVersion

[Setup]
#ifdef IsolatedTestRun
AppId={{d9f48a10-7c21-4e9b-9c00-6d6564696173}
PrivilegesRequired=lowest
CreateUninstallRegKey=no
UpdateUninstallLogAppName=no
OutputBaseFilename=MediAsist-IsolatedTest-{#AppVersion}-Setup-x64
#else
AppId={{56a9ea1b-5e25-4c9b-acf3-b576dda217d8}
PrivilegesRequired=admin
OutputBaseFilename=MediAsist-{#AppVersion}-Setup-x64
#endif
AppName=MediAsist
AppVersion={#AppDisplayVersion}
AppVerName=MediAsist {#AppDisplayVersion}
UninstallDisplayName=MediAsist {#AppDisplayVersion}
VersionInfoVersion={#AppVersion}
AppPublisher=mburakharput
DefaultDirName={autopf}\MediAsist
UsePreviousAppDir=no
DisableDirPage=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
OutputDir={#OutDir}
SetupIconFile=..\..\tasarim\MediAsist.ico
UninstallDisplayIcon={app}\MediAsist.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=yes
CloseApplications=no
RestartApplications=no

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
turkish.DesktopShortcut=Masaüstünde kısayol oluştur
english.DesktopShortcut=Create a desktop shortcut
turkish.ComponentChoiceTitle=Medya bileşenleri
turkish.ComponentChoiceSubtitle=Eksik araçlar MediAsist kurulumunu engellemez.
turkish.ComponentChoiceNow=Şimdi denetle ve tamamla (MediAsist açılınca onay vererek)
turkish.ComponentChoiceLater=Kurulumdan sonra tamamla (Bileşenler ekranından)
english.ComponentChoiceTitle=Media components
english.ComponentChoiceSubtitle=Missing tools will never block the MediAsist installation.
english.ComponentChoiceNow=Check and complete now (approve in the application)
english.ComponentChoiceLater=Complete later from the Components screen

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

#ifndef IsolatedTestRun
[Icons]
Name: "{autoprograms}\MediAsist"; Filename: "{app}\MediAsist.exe"

[Run]
Filename: "{app}\MediAsist.exe"; Parameters: "--bilesen-kurulum"; Description: "{cm:LaunchProgram,MediAsist}"; Flags: nowait postinstall skipifsilent runasoriginaluser; Check: InstallComponentsNow
Filename: "{app}\MediAsist.exe"; Description: "{cm:LaunchProgram,MediAsist}"; Flags: nowait postinstall skipifsilent runasoriginaluser; Check: InstallComponentsLater

[UninstallDelete]
Type: files; Name: "{autodesktop}\MediAsist.lnk"
#endif

[Code]
var
  DesktopShortcutCheck: TNewCheckBox;
  ShortcutPositioned: Boolean;
  ComponentChoice: TInputOptionWizardPage;

function InstallComponentsNow: Boolean;
begin
  Result := (not WizardSilent) and Assigned(ComponentChoice) and ComponentChoice.Values[0];
end;

function InstallComponentsLater: Boolean;
begin
  Result := not InstallComponentsNow;
end;

function HasTool(const AppFolder: String; const Name: String): Boolean;
begin
  Result := FileExists(AppFolder + '\' + Name);
end;

function PreliminaryMissingTools: String;
var
  LocalComponents: String;
  ProgramFiles64: String;
begin
  LocalComponents := GetEnv('LOCALAPPDATA') + '\MediAsist\components';
  ProgramFiles64 := ExpandConstant('{pf64}');
  Result := '';
  if not ((HasTool(LocalComponents + '\ffmpeg', 'ffmpeg.exe') and
           HasTool(LocalComponents + '\ffmpeg', 'ffprobe.exe')) or
          (HasTool(ProgramFiles64 + '\ffmpeg\bin', 'ffmpeg.exe') and
           HasTool(ProgramFiles64 + '\ffmpeg\bin', 'ffprobe.exe'))) then
    Result := 'FFmpeg / FFprobe';
  if not ((HasTool(LocalComponents + '\mkvtoolnix', 'mkvmerge.exe') and
           HasTool(LocalComponents + '\mkvtoolnix', 'mkvextract.exe') and
           HasTool(LocalComponents + '\mkvtoolnix', 'mkvpropedit.exe')) or
          (HasTool(ProgramFiles64 + '\MKVToolNix', 'mkvmerge.exe') and
           HasTool(ProgramFiles64 + '\MKVToolNix', 'mkvextract.exe') and
           HasTool(ProgramFiles64 + '\MKVToolNix', 'mkvpropedit.exe'))) then
  begin
    if Result <> '' then Result := Result + ', ';
    Result := Result + 'MKVToolNix';
  end;
  if not ((HasTool(LocalComponents + '\7zip', '7z.exe') and
           HasTool(LocalComponents + '\7zip', '7z.dll')) or
          (HasTool(ProgramFiles64 + '\7-Zip', '7z.exe') and
           HasTool(ProgramFiles64 + '\7-Zip', '7z.dll'))) then
  begin
    if Result <> '' then Result := Result + ', ';
    Result := Result + '7-Zip';
  end;
  if Result = '' then
    Result := 'Bilinen kurulum konumlarında eksik araç saptanmadı.'
  else
    Result := 'Olası eksikler (ön kontrol): ' + Result + '.';
  Result := Result + #13#10 +
    'PATH ve sürüm uyumluluğu MediAsist Bileşenler ekranında yeniden denetlenir.';
end;

procedure InitializeWizard;
begin
  ComponentChoice := CreateInputOptionPage(wpSelectTasks,
    ExpandConstant('{cm:ComponentChoiceTitle}'),
    ExpandConstant('{cm:ComponentChoiceSubtitle}'),
    PreliminaryMissingTools + #13#10 +
    'Kurulum hiçbir zaman eksik medya aracı nedeniyle engellenmez. ' +
    'İndirme yalnız uygulamadaki ayrıca verdiğiniz onayla başlar.',
    True, False);
  ComponentChoice.Add(ExpandConstant('{cm:ComponentChoiceNow}'));
  ComponentChoice.Add(ExpandConstant('{cm:ComponentChoiceLater}'));
  ComponentChoice.Values[1] := True;
  DesktopShortcutCheck := TNewCheckBox.Create(WizardForm);
  DesktopShortcutCheck.Parent := WizardForm.FinishedPage;
  DesktopShortcutCheck.Left := WizardForm.FinishedLabel.Left;
  DesktopShortcutCheck.Top := 0;
  DesktopShortcutCheck.Width := WizardForm.FinishedLabel.Width;
  DesktopShortcutCheck.Height := ScaleY(24);
  DesktopShortcutCheck.Caption := ExpandConstant('{cm:DesktopShortcut}');
  DesktopShortcutCheck.Checked := False;
end;

#ifndef AppVersion
#define AppVersion "2026.10.24.5"
#endif
#if Pos(".", AppVersion) == 5
#define AppDisplayVersion Copy(AppVersion, 6, Len(AppVersion) - 5)
#else
#define AppDisplayVersion AppVersion
#endif
[Setup]
AppId={{56a9ea1b-5e25-4c9b-acf3-b576dda217d8}
AppName=MediAsist
AppVersion={#AppDisplayVersion}
AppVerName=MediAsist {#AppDisplayVersion}
UninstallDisplayName=MediAsist {#AppDisplayVersion}
VersionInfoVersion={#AppVersion}
AppPublisher=mburakharput
DefaultDirName={autopf}\MediAsist
PrivilegesRequired=admin
UsePreviousAppDir=no
DisableDirPage=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
OutputDir=..\release
OutputBaseFilename=MediAsist-{#AppVersion}-Setup-x64
SetupIconFile=..\tasarim\MediAsist.ico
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
turkish.ComponentChoiceTitle=Medya bilesenleri
turkish.ComponentChoiceSubtitle=Eksik araclar MediAsist kurulumunu engellemez.
turkish.ComponentChoiceNow=Simdi denetle ve indir (uygulamadan onay vererek)
turkish.ComponentChoiceLater=Kurulumdan sonra Bilesenler ekranindan tamamla
english.ComponentChoiceTitle=Media components
english.ComponentChoiceSubtitle=Missing tools will never block the MediAsist installation.
english.ComponentChoiceNow=Check and download now (approve in the application)
english.ComponentChoiceLater=Complete later from the Components screen
[Files]
Source: "..\dist\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{autoprograms}\MediAsist"; Filename: "{app}\MediAsist.exe"
[Run]
Filename: "{app}\MediAsist.exe"; Parameters: "--bilesen-kurulum"; Description: "{cm:LaunchProgram,MediAsist}"; Flags: nowait postinstall skipifsilent runasoriginaluser; Check: InstallComponentsNow
Filename: "{app}\MediAsist.exe"; Description: "{cm:LaunchProgram,MediAsist}"; Flags: nowait postinstall skipifsilent runasoriginaluser; Check: InstallComponentsLater

[UninstallDelete]
Type: files; Name: "{autodesktop}\MediAsist.lnk"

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

procedure InitializeWizard;
begin
  ComponentChoice := CreateInputOptionPage(wpSelectTasks,
    ExpandConstant('{cm:ComponentChoiceTitle}'),
    ExpandConstant('{cm:ComponentChoiceSubtitle}'),
    'FFmpeg, MKVToolNix ve 7-Zip eksikse uygulama Bileşenler ekranında listeler. ' +
    'İndirme yalnız sizin ayrı onayınızla başlar. Bu seçimi sonra değiştirebilirsiniz.',
    True, False);
  ComponentChoice.Add(ExpandConstant('{cm:ComponentChoiceNow}'));
  ComponentChoice.Add(ExpandConstant('{cm:ComponentChoiceLater}'));
  ComponentChoice.Values[1] := True;  // Safe default: install without downloads. Runtime check remains available. 
  DesktopShortcutCheck := TNewCheckBox.Create(WizardForm);
  DesktopShortcutCheck.Parent := WizardForm.FinishedPage;
  DesktopShortcutCheck.Left := WizardForm.FinishedLabel.Left;
  DesktopShortcutCheck.Top := 0;
  DesktopShortcutCheck.Width := WizardForm.FinishedLabel.Width;
  DesktopShortcutCheck.Height := ScaleY(24);
  DesktopShortcutCheck.Caption := ExpandConstant('{cm:DesktopShortcut}');
  DesktopShortcutCheck.Checked := False;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = wpFinished) and (not ShortcutPositioned) then
  begin
    ShortcutPositioned := True;
    DesktopShortcutCheck.Top := WizardForm.RunList.Top;
    WizardForm.RunList.Top := WizardForm.RunList.Top + ScaleY(30);
    WizardForm.RunList.Height := WizardForm.RunList.Height - ScaleY(30);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssDone) and (not WizardSilent) and DesktopShortcutCheck.Checked then
    CreateShellLink(ExpandConstant('{autodesktop}\MediAsist.lnk'),
      'MediAsist', ExpandConstant('{app}\MediAsist.exe'), '',
      ExpandConstant('{app}'), ExpandConstant('{app}\MediAsist.exe'), 0, SW_SHOWNORMAL);
end;

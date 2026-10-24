#ifndef AppVersion
#define AppVersion "2026.10.24.5"
#endif
[Setup]
AppId={{56a9ea1b-5e25-4c9b-acf3-b576dda217d8}
AppName=MediAsist
AppVersion={#AppVersion}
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
CloseApplications=no
RestartApplications=no
[Files]
Source: "..\dist\MediAsist-Tasinabilir\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{autoprograms}\MediAsist"; Filename: "{app}\MediAsist.exe"
[Run]
Filename: "{app}\MediAsist.exe"; Description: "{cm:LaunchProgram,MediAsist}"; Flags: nowait postinstall skipifsilent runasoriginaluser

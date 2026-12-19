; Inno Setup: instalador do programa (spec 008, RF-805). A marca vem do build.py (spec 036):
; /DAppVersion, /DSourceDir, /DAppId, /DAppName, /DShortName e /DPublisher; e o arquivo do fluxo (spec 057):
; /DFileExt, /DFileDesc e /DProgId.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef ShortName
  #error Rode pelo packaging/build.py, que passa a marca.
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\" + ShortName
#endif

[Setup]
AppId={{{#AppId}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#Publisher}
; Instalação por usuário: não pede administrador.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#ShortName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\{#ShortName}.exe
SetupIconFile=prodata.ico
; Telas do instalador com a marca (geradas por make_icon.py)
WizardImageFile=wizard-100.bmp,wizard-150.bmp,wizard-200.bmp
WizardSmallImageFile=wizard-small-100.bmp,wizard-small-150.bmp,wizard-small-200.bmp
OutputDir=..\dist
OutputBaseFilename={#ShortName}-{#AppVersion}-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; O Windows redesenha os ícones dos arquivos do fluxo depois de instalar e de desinstalar (spec 057).
ChangesAssociations=yes

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Registry]
; Arquivo do fluxo com a extensão e o ícone da marca, só para este usuário (spec 057, RF-5711). Desinstalar apaga.
Root: HKCU; Subkey: "Software\Classes\.{#FileExt}"; ValueType: string; ValueName: ""; ValueData: "{#ProgId}"; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\{#ProgId}"; ValueType: string; ValueName: ""; ValueData: "{#FileDesc}"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\{#ProgId}\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\arquivo.ico"
Root: HKCU; Subkey: "Software\Classes\{#ProgId}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#ShortName}.exe"" ""%1"""

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#ShortName}.exe"
Name: "{group}\Desinstalar {#AppName}"; Filename: "{uninstallexe}"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\{#ShortName}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#ShortName}.exe"; Description: "Abrir o {#AppName} agora"; Flags: nowait postinstall skipifsilent
; A atualização pedida dentro do programa (spec 075) instala em silêncio e abre a versão nova no fim.
Filename: "{app}\{#ShortName}.exe"; Flags: nowait; Check: ReopenAfterUpdate

; Os dados do usuário ficam em %LOCALAPPDATA%\<pasta de dados da marca> (fora de {app}) e não são
; removidos na desinstalação: fluxos, datasets e conexões sobrevivem a reinstalações.

[Code]
function ReopenAfterUpdate: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:REABRIR|0}') = '1');
end;

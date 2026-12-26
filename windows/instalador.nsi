; Instalador por usuario: el programa no pide permisos de administrador.
; Solo los pide, por su cuenta, el instalador oficial de la FNMT.
Unicode true
!include MUI2.nsh
!include LogicLib.nsh
!include x64.nsh
!include WinVer.nsh
!include Sections.nsh

Name "Firma DNIe"
OutFile "salida\FirmaDNIe-Instalador.exe"
InstallDir "$LOCALAPPDATA\Programs\Firma DNIe"
RequestExecutionLevel user
SetCompressor /SOLID lzma
VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=3082 "ProductName" "Firma DNIe"
VIAddVersionKey /LANG=3082 "FileDescription" "Instalador de Firma DNIe (no oficial)"
VIAddVersionKey /LANG=3082 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=3082 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=3082 "LegalCopyright" "Licencia MIT"

!define CLAVE "Software\Microsoft\Windows\CurrentVersion\Uninstall\FirmaDNIe"
!define POWERSHELL "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"

!define MUI_ICON "salida\app\icono.ico"
!define MUI_WELCOMEPAGE_TITLE "Firma DNIe"
!define MUI_WELCOMEPAGE_TEXT "Firma PDF con tu DNI electrónico y un lector USB.$\r$\n$\r$\nEs un proyecto independiente, no una aplicación oficial. En el siguiente paso eliges qué programas oficiales instalar: se descargan de la web del organismo y solo se abren si son los auténticos.$\r$\n$\r$\nSi ya tenías Firma DNIe abierto, ciérralo antes de seguir."
!define MUI_FINISHPAGE_RUN "$INSTDIR\python\pythonw.exe"
!define MUI_FINISHPAGE_RUN_PARAMETERS "-m firma_dnie"
!define MUI_FINISHPAGE_RUN_TEXT "Abrir Firma DNIe"
!insertmacro MUI_PAGE_WELCOME
!define MUI_COMPONENTSPAGE_SMALLDESC
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Spanish"

Function .onInit
  ${IfNot} ${AtLeastWin10}
    MessageBox MB_ICONSTOP "Firma DNIe necesita Windows 10 u 11. Tu Windows ya no recibe arreglos de seguridad y no es buen sitio para usar el PIN del DNI." /SD IDOK
    Abort
  ${EndIf}
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "Firma DNIe necesita Windows de 64 bits." /SD IDOK
    Abort
  ${EndIf}
  ${If} ${IsNativeARM64}
    MessageBox MB_ICONSTOP "Este instalador todavía no vale para Windows en ARM." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Section "Firma DNIe" SEC_APP
  SectionIn RO
  SetShellVarContext current
  ; Fuera restos de una versión anterior: solo las dos carpetas que crea este instalador
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\app"
  SetOutPath "$INSTDIR\python"
  File /r "salida\python\*"
  SetOutPath "$INSTDIR\app"
  File /r "salida\app\*"
  WriteUninstaller "$INSTDIR\Desinstalar.exe"

  SetOutPath "$INSTDIR"
  CreateShortcut "$DESKTOP\Firma DNIe.lnk" "$INSTDIR\python\pythonw.exe" "-m firma_dnie" "$INSTDIR\app\icono.ico"
  CreateShortcut "$SMPROGRAMS\Firma DNIe.lnk" "$INSTDIR\python\pythonw.exe" "-m firma_dnie" "$INSTDIR\app\icono.ico"

  WriteRegStr HKCU "${CLAVE}" "DisplayName" "Firma DNIe"
  WriteRegStr HKCU "${CLAVE}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${CLAVE}" "Publisher" "Firma DNIe"
  WriteRegStr HKCU "${CLAVE}" "DisplayIcon" "$INSTDIR\app\icono.ico"
  WriteRegStr HKCU "${CLAVE}" "UninstallString" '"$INSTDIR\Desinstalar.exe"'
  WriteRegStr HKCU "${CLAVE}" "QuietUninstallString" '"$INSTDIR\Desinstalar.exe" /S'
  WriteRegDWORD HKCU "${CLAVE}" "NoModify" 1
  WriteRegDWORD HKCU "${CLAVE}" "NoRepair" 1
SectionEnd

; Descarga un instalador oficial, comprueba que es auténtico (oficial.ps1) y lo abre. windows/revisar_fuentes.py vigila estas líneas cada semana.
!macro OFICIAL ID NOMBRE URL CONTROL ABRIR WEB
Section "${NOMBRE}" ${ID}
  ${If} ${Silent}
    Return ; sin nadie delante no se instalan programas de terceros
  ${EndIf}
  !if ${ID} == SEC_DNI
    ${If} ${FileExists} "$WINDIR\Sysnative\DNIe_P11_x64.dll"
    ${OrIf} ${FileExists} "$WINDIR\Sysnative\FNMT_P11_x64.dll"
      DetailPrint "${NOMBRE}: ya está instalado."
      Return
    ${EndIf}
  !endif
  DetailPrint "Descargando ${NOMBRE}…"
  InitPluginsDir
  CreateDirectory "$PLUGINSDIR\${ID}"
  File "/oname=$PLUGINSDIR\oficial.ps1" "oficial.ps1"
  nsExec::ExecToLog `"${POWERSHELL}" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$PLUGINSDIR\oficial.ps1" "${URL}" "${CONTROL}" "$PLUGINSDIR\${ID}"`
  Pop $0
  ${If} $0 != 0 ; una descarga cortada a medias también se rechaza: se intenta una segunda vez
    DetailPrint "Reintentando…"
    nsExec::ExecToLog `"${POWERSHELL}" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$PLUGINSDIR\oficial.ps1" "${URL}" "${CONTROL}" "$PLUGINSDIR\${ID}"`
    Pop $0
  ${EndIf}
  ${If} $0 != 0
  ${OrIfNot} ${FileExists} "$PLUGINSDIR\${ID}\${ABRIR}"
    MessageBox MB_OK|MB_ICONEXCLAMATION "No he podido descargar «${NOMBRE}» o no es el archivo que esperaba, así que no lo instalo.$\r$\n$\r$\nTe abro su web oficial para que lo bajes de allí." /SD IDOK
    ExecShell "open" "${WEB}"
    Return
  ${EndIf}
  DetailPrint "Abriendo ${NOMBRE}…"
  ExecShellWait "open" "$PLUGINSDIR\${ID}\${ABRIR}"
SectionEnd
!macroend

!insertmacro OFICIAL SEC_DNI "Controlador del DNIe (FNMT)" "https://www.sede.fnmt.gob.es/documents/10445900/10900326/Instalador_Tarjetas_TC-FNMT_DNIe_x64.exe" "firmante:D56E917B02667E3FC45B6AAEF8613550C8B1A5889EAD320831D8185FD4AF72B9" "Instalador_Tarjetas_TC-FNMT_DNIe_x64.exe" "https://www.sede.fnmt.gob.es/descargas/descarga-software"
!insertmacro OFICIAL SEC_AUTOFIRMA "AutoFirma (Gobierno de España)" "https://firmaelectronica.gob.es/content/dam/firmaelectronica/descargas-software/autofirma19/Autofirma64.zip" "9963173E6B268E38959F4532429E4E66513AFFA18D7222004BA523B7DE4B6D7C" "Autofirma_64_v1_9_installer.exe" "https://firmaelectronica.gob.es/descargas"
!insertmacro OFICIAL SEC_CONFIGURADOR "Configurador FNMT (certificado digital)" "https://descargas.cert.fnmt.es/Windows/Configurador_FNMT_5.1.3_64bits.exe" "19B8F4A0291D6CB36B86B8ABFD2C9AAE6C3D4BEB1C6CE20C820ED2BE7A631B83" "Configurador_FNMT_5.1.3_64bits.exe" "https://www.sede.fnmt.gob.es/descargas/descarga-software"

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SEC_APP} "El programa. No pide permisos de administrador."
  !insertmacro MUI_DESCRIPTION_TEXT ${SEC_DNI} "Imprescindible para leer el DNI. 35 MB."
  !insertmacro MUI_DESCRIPTION_TEXT ${SEC_AUTOFIRMA} "Para firmar dentro de las webs públicas. 137 MB. Añade su propio certificado a los navegadores."
  !insertmacro MUI_DESCRIPTION_TEXT ${SEC_CONFIGURADOR} "Hace falta para pedir el certificado digital de la FNMT. 47 MB."
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Section Uninstall
  SetShellVarContext current
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\app"
  Delete "$INSTDIR\Desinstalar.exe"
  RMDir "$INSTDIR"
  Delete "$DESKTOP\Firma DNIe.lnk"
  Delete "$SMPROGRAMS\Firma DNIe.lnk"
  DeleteRegKey HKCU "${CLAVE}"
SectionEnd

# Descarga un instalador oficial y lo conserva solo si es auténtico. Lo usa instalador.nsi.
# Control: SHA-256 del archivo, o «firmante:» y el SHA-256 del certificado que debe firmarlo (la FNMT reparte
# varias versiones del controlador en la misma dirección).
param([string]$Url, [string]$Control, [string]$Carpeta)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = 'Tls12'
$archivo = Join-Path $Carpeta (Split-Path -Leaf $Url)
Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $archivo
if ($Control -like 'firmante:*') {
  $firma = Get-AuthenticodeSignature -LiteralPath $archivo
  $bien = $false
  if ($firma.Status -eq 'Valid') {
    $sha = [Security.Cryptography.SHA256]::Create().ComputeHash($firma.SignerCertificate.RawData)
    $bien = ([BitConverter]::ToString($sha) -replace '-') -eq $Control.Substring(9)
  }
} else {
  $bien = (Get-FileHash -Algorithm SHA256 -LiteralPath $archivo).Hash -eq $Control
}
if (-not $bien) {
  Write-Output "Rechazado: $((Get-Item -LiteralPath $archivo).Length) bytes, SHA-256 $((Get-FileHash -Algorithm SHA256 -LiteralPath $archivo).Hash), firma $((Get-AuthenticodeSignature -LiteralPath $archivo).Status)"
  Remove-Item -LiteralPath $archivo
  exit 3
}
if ($archivo -like '*.zip') { Expand-Archive -LiteralPath $archivo -DestinationPath $Carpeta }

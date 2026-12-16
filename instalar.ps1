# Prepara el entorno portatil del programa: Python embebido oficial (python.org)
# dentro de la carpeta "runtime" y las librerias de requirements.txt.
# No instala nada en Windows ni modifica el PATH.
param([switch]$Dev)
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$pyVer = '3.14.10'
$rt = Join-Path $root 'runtime\python'
$py = Join-Path $rt 'python.exe'

if (-not (Test-Path $py)) {
  Write-Host "Descargando Python $pyVer portatil desde python.org..."
  New-Item -ItemType Directory -Force $rt | Out-Null
  $zip = Join-Path $env:TEMP "python-$pyVer-embed-amd64.zip"
  Invoke-WebRequest "https://www.python.org/ftp/python/$pyVer/python-$pyVer-embed-amd64.zip" -OutFile $zip -UseBasicParsing
  Expand-Archive $zip -DestinationPath $rt -Force
  Remove-Item $zip -Force

  # Habilitar site-packages en el Python embebido
  $pth = Get-ChildItem $rt -Filter 'python*._pth' | Select-Object -First 1
  $lines = Get-Content $pth.FullName | ForEach-Object { if ($_ -match '^\s*#\s*import site') { 'import site' } else { $_ } }
  Set-Content -Path $pth.FullName -Value $lines -Encoding ascii

  Write-Host "Instalando pip..."
  $gp = Join-Path $env:TEMP 'get-pip.py'
  Invoke-WebRequest 'https://bootstrap.pypa.io/get-pip.py' -OutFile $gp -UseBasicParsing
  & $py $gp --no-warn-script-location
  if ($LASTEXITCODE -ne 0) { throw "No se pudo instalar pip" }
  Remove-Item $gp -Force
}

Write-Host "Instalando librerias del programa..."
# requirements.lock = versiones exactas con las que se probo el programa
$req = Join-Path $root 'requirements.lock'
if (-not (Test-Path $req)) { $req = Join-Path $root 'requirements.txt' }
& $py -m pip install --disable-pip-version-check --no-warn-script-location -r $req
if ($LASTEXITCODE -ne 0) { throw "Fallo la instalacion de librerias" }
if ($Dev) {
  & $py -m pip install --disable-pip-version-check --no-warn-script-location -r (Join-Path $root 'requirements-dev.txt')
  if ($LASTEXITCODE -ne 0) { throw "Fallo la instalacion de librerias de desarrollo" }
}
Write-Host "Listo. Use 'Iniciar Contabilidad.bat' para abrir el programa."

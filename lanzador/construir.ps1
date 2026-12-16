# Compila Contabilidad.exe con el compilador de C# que ya trae Windows (.NET Framework 4). No descarga nada.
#
# Uso (desde cualquier carpeta):
#   powershell -NoProfile -ExecutionPolicy Bypass -File lanzador\construir.ps1 [-Icono]
#   -Icono vuelve a dibujar el icono a partir del monograma de la marca.
#
# Ojo: cada compilacion produce un archivo nuevo, y Windows 11 con "Control inteligente de aplicaciones" bloquea los
# .exe nuevos sin firma digital hasta conocer su reputacion. Por eso el programa no depende de este .exe: los accesos
# directos abren runtime\python\pythonw.exe run.py --ventana (firmado). Compile solo cuando cambie Contabilidad.cs.
param([switch]$Icono)

$ErrorActionPreference = 'Stop'
$aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
$programa = Split-Path -Parent $aqui
# El .exe queda junto a la carpeta "programa" si existe esa estructura; si no, junto a run.py.
if ((Split-Path -Leaf $programa) -eq 'programa') { $destino = Split-Path -Parent $programa } else { $destino = $programa }

$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path $csc)) { throw "No se encontro el compilador de C# de Windows: $csc" }
$python = Join-Path $programa 'runtime\python\python.exe'
$ico = Join-Path $aqui 'contabilidad.ico'

if ($Icono -or -not (Test-Path $ico)) {
    & $python -I (Join-Path $aqui 'hacer_icono.py')
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo generar el icono.' }
}

# Se compila en una carpeta aparte con el nombre definitivo (queda como "nombre original" dentro del .exe).
$temporal = Join-Path $aqui 'compilado'
New-Item -ItemType Directory -Force $temporal | Out-Null
$nuevo = Join-Path $temporal 'Contabilidad.exe'
if (Test-Path $nuevo) { Remove-Item -LiteralPath $nuevo -Force }
& $csc /nologo /target:winexe /platform:x64 /optimize+ /warn:4 `
    "/out:$nuevo" "/win32icon:$ico" "/win32manifest:$(Join-Path $aqui 'app.manifest')" `
    /r:System.dll /r:System.Windows.Forms.dll `
    (Join-Path $aqui 'Contabilidad.cs')
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $nuevo)) { throw 'La compilacion fallo.' }

$final = Join-Path $destino 'Contabilidad.exe'
try {
    Move-Item -LiteralPath $nuevo -Destination $final -Force
} catch {
    throw "No se pudo reemplazar $final. Cierre Contabilidad y vuelva a intentar."
}
Remove-Item -LiteralPath $temporal -Force -ErrorAction SilentlyContinue
"Listo: $final ($([math]::Round((Get-Item $final).Length / 1KB)) KB)"

# Comprueba si Windows deja abrir el .exe nuevo (sin tocar datos).
$aceptado = $false
for ($i = 1; $i -le 3 -and -not $aceptado; $i++) {
    try {
        $p = Start-Process -FilePath $final -ArgumentList '--comprobar' -PassThru -Wait -ErrorAction Stop
        $aceptado = ($p.ExitCode -eq 0)
    } catch {
        Start-Sleep -Seconds 3
    }
}
if ($aceptado) { 'Windows permite abrir Contabilidad.exe.' }
else { Write-Warning 'Windows todavia no permite abrir este Contabilidad.exe nuevo (Control inteligente de aplicaciones). El programa igual se abre con los accesos directos.' }

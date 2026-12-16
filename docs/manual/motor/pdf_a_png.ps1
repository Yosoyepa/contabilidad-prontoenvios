# Pasa cada página de un PDF a una imagen PNG con el lector de PDF de Windows (Windows.Data.Pdf).
# Uso (PowerShell 5.1):  pdf_a_png.ps1 -Pdf <archivo.pdf> -Carpeta <carpeta> [-Ancho 1275]
# Deja <carpeta>\pagina-01.png, pagina-02.png, ...  (1275 px de ancho = 150 ppp en papel carta)
# Al final escribe «LISTO <n>» (n = páginas). PowerShell 5.1 a veces se cae al cerrar los objetos de Windows ya con
# todo escrito (código 0xC0000005): por eso quien lo llama mira esa línea y las imágenes, no solo el código de salida.
# El archivo se guarda en UTF-8 con BOM, para que PowerShell 5.1 lea bien las tildes de estos comentarios.
param(
    [Parameter(Mandatory = $true)][string]$Pdf,
    [Parameter(Mandatory = $true)][string]$Carpeta,
    [int]$Ancho = 1275
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Data.Pdf.PdfDocument, Windows.Data.Pdf, ContentType = WindowsRuntime]
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType = WindowsRuntime]

$metodos = [System.WindowsRuntimeSystemExtensions].GetMethods()
$comoTarea = $metodos | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
$comoAccion = $metodos | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' } | Select-Object -First 1

function Esperar-Operacion($operacion, [Type]$tipo) {
    $tarea = $comoTarea.MakeGenericMethod($tipo).Invoke($null, @($operacion))
    $tarea.Wait() | Out-Null
    return $tarea.Result
}
function Esperar-Accion($accion) {
    $tarea = $comoAccion.Invoke($null, @($accion))
    $tarea.Wait() | Out-Null
}

New-Item -ItemType Directory -Force -Path $Carpeta | Out-Null
$archivo = Esperar-Operacion ([Windows.Storage.StorageFile]::GetFileFromPathAsync($Pdf)) ([Windows.Storage.StorageFile])
$documento = Esperar-Operacion ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($archivo)) ([Windows.Data.Pdf.PdfDocument])
$paginas = $documento.PageCount
for ($i = 0; $i -lt $paginas; $i++) {
    $pagina = $documento.GetPage($i)
    $flujo = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
    $opciones = New-Object Windows.Data.Pdf.PdfPageRenderOptions
    $opciones.DestinationWidth = [uint32]$Ancho
    $opciones.DestinationHeight = [uint32][Math]::Round($Ancho * $pagina.Size.Height / $pagina.Size.Width)
    Esperar-Accion ($pagina.RenderToStreamAsync($flujo, $opciones))
    $destino = Join-Path $Carpeta ('pagina-{0:D2}.png' -f ($i + 1))
    $lectura = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($flujo.GetInputStreamAt(0))
    $salida = [System.IO.File]::Create($destino)
    try { $lectura.CopyTo($salida) } finally { $salida.Dispose(); $lectura.Dispose() }
    $flujo.Dispose()
    $pagina.Dispose()
}
$documento = $null
$archivo = $null
[System.GC]::Collect()
[System.GC]::WaitForPendingFinalizers()
Write-Output ("LISTO {0}" -f $paginas)
[Environment]::Exit(0)

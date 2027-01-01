# Deshace instalar.ps1: devuelve sus entradas de las copias y saca sus archivos sueltos. Las copias,
# sus lineas de la lista y files_override se quitan solo si no queda nada de otra instalacion.
param(
    [string]$Cliente = (Join-Path $env:USERPROFILE 'Documents\UOAscension-IA\ClassicUO-Client')
)
$ErrorActionPreference = 'Stop'
$aqui = $PSScriptRoot
$uo = Split-Path -Parent $aqui
if (Get-Process -Name cuo -ErrorAction SilentlyContinue) { throw 'Cerra el cliente antes de desinstalar.' }
$manifiesto = Get-Content (Join-Path $aqui 'manifest.json') -Raw | ConvertFrom-Json
$destino = Join-Path $uo 'uoa-armas'
$lista = Join-Path $destino 'uofiles_override.txt'
$propios = 'anim.mul', 'anim.idx', 'tiledata.mul'

# Las copias son compartidas: primero se devuelven a su estado original solo las entradas propias.
function Devolver([string]$nombre, [long]$desde, [int]$largo) {
    $copia = Join-Path $destino $nombre
    if (-not (Test-Path $copia)) { return }
    $datos = New-Object byte[] $largo
    $origen = [IO.File]::OpenRead((Join-Path $uo $nombre))
    try { $origen.Position = $desde; [void]$origen.Read($datos, 0, $largo) }
    finally { $origen.Dispose() }
    $salida = [IO.File]::Open($copia, 'Open', 'ReadWrite')
    try { $salida.Position = $desde; $salida.Write($datos, 0, $largo) }
    finally { $salida.Dispose() }
}
Devolver 'anim.idx' ((35000 + ($manifiesto.anim - 400) * 175) * 12) (175 * 12)
foreach ($t in $manifiesto.tiles) { Devolver 'tiledata.mul' $t.offset 41 }

# si el indice y tiledata quedan iguales a los del juego, no hay nada de nadie en las copias
$ajeno = $false
foreach ($nombre in 'anim.idx', 'tiledata.mul') {
    $copia = Join-Path $destino $nombre
    if ((Test-Path $copia) -and
        (Get-FileHash $copia).Hash -ne (Get-FileHash (Join-Path $uo $nombre)).Hash) { $ajeno = $true }
}

if ($ajeno) {
    Write-Host 'Las copias tienen cosas de otra instalacion; quedan puestas.'
}
else {
    $quedan = @()
    if (Test-Path $lista) {
        $quedan = @([IO.File]::ReadAllLines($lista) | Where-Object { $_.Split('=')[0] -notin $propios })
    }
    $enUso = @($quedan | Where-Object { $_ -match '^\s*[^#;\s][^=]*=' }).Count -gt 0
    if ($enUso) {
        [IO.File]::WriteAllLines($lista, [string[]]$quedan)
        Write-Host 'La lista tiene archivos de otra instalacion; files_override queda puesto.'
    }
    else {
        foreach ($a in @(Get-ChildItem -Path (Join-Path $Cliente 'bin') -Filter settings.json -Recurse -File -ErrorAction SilentlyContinue)) {
            $texto = [IO.File]::ReadAllText($a.FullName)
            if ($texto -match '"files_override"\s*:\s*"[^"]*uoa-armas[^"]*"') {
                $texto = [regex]::Replace($texto, '"files_override"\s*:\s*"[^"]*"', '"files_override": null')
                [IO.File]::WriteAllText($a.FullName, $texto)
                Write-Host "Cliente restaurado: $($a.FullName)"
            }
        }
        if (Test-Path $lista) { Remove-Item $lista }
    }
    foreach ($nombre in $propios) {
        $copia = Join-Path $destino $nombre
        if (Test-Path $copia) { Remove-Item $copia }
    }
}
foreach ($archivo in $manifiesto.files) {
    $final = Join-Path $uo $archivo
    if (Test-Path $final) { Remove-Item $final }
}
if ((Test-Path $destino) -and -not (Get-ChildItem $destino -Force)) { Remove-Item $destino }
Write-Host 'Listo. Los archivos del juego nunca se modificaron.'

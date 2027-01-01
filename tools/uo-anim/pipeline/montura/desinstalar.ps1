# Saca la montura de las copias de uoa-armas. Si las copias no tienen nada mas, las borra y apaga files_override.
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
if (-not (Test-Path (Join-Path $destino 'anim.idx'))) { Write-Host 'No esta instalada.'; return }

# devuelve un tramo de una copia a como esta en el archivo del juego
function Restaurar([string]$nombre, [long]$desde, [int]$largo) {
    $bytes = New-Object byte[] $largo
    $original = [IO.File]::Open((Join-Path $uo $nombre), 'Open', 'Read', 'Read')
    try { $original.Position = $desde; [void]$original.Read($bytes, 0, $largo) }
    finally { $original.Dispose() }
    $copia = [IO.File]::Open((Join-Path $destino $nombre), 'Open', 'ReadWrite')
    try { $copia.Position = $desde; $copia.Write($bytes, 0, $largo) }
    finally { $copia.Dispose() }
}
Restaurar 'anim.idx' ((22000 + ($manifiesto.body - 200) * 65) * 12) (65 * 12)
Restaurar 'tiledata.mul' $manifiesto.tileOffset 41

$limpio = $true
foreach ($nombre in 'anim.idx', 'tiledata.mul') {
    if ((Get-FileHash (Join-Path $destino $nombre)).Hash -ne (Get-FileHash (Join-Path $uo $nombre)).Hash) { $limpio = $false }
}
if (-not $limpio) {
    Write-Host 'Montura quitada. Las copias tienen otras cosas instaladas y quedan puestas.'
    return
}

$quedan = @()
if (Test-Path $lista) {
    $quedan = @([IO.File]::ReadAllLines($lista) | Where-Object { $_.Split('=')[0] -notin $propios })
}
if (@($quedan | Where-Object { $_ -match '^\s*[^#;\s][^=]*=' }).Count -gt 0) {
    [IO.File]::WriteAllLines($lista, [string[]]$quedan)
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
if ((Test-Path $destino) -and -not (Get-ChildItem $destino -Force)) { Remove-Item $destino }
Write-Host 'Montura quitada. Los archivos del juego nunca se modificaron.'

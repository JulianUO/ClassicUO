# Deshace instalar.ps1: saca sus lineas de la lista, sus archivos sueltos y sus copias.
# files_override se apaga solo si la lista queda vacia.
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

# la lista es compartida: salen solo las lineas propias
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
foreach ($archivo in $manifiesto.files) {
    $final = Join-Path $uo $archivo
    if (Test-Path $final) { Remove-Item $final }
}
foreach ($nombre in $propios) {
    $copia = Join-Path $destino $nombre
    if (Test-Path $copia) { Remove-Item $copia }
}
if ((Test-Path $destino) -and -not (Get-ChildItem $destino -Force)) { Remove-Item $destino }
Write-Host 'Listo. Los archivos del juego nunca se modificaron.'

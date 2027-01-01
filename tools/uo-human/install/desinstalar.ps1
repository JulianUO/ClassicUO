# Deshace instalar.ps1: saca files_override, los archivos sueltos y las copias.
param(
    [string]$Cliente = (Join-Path $env:USERPROFILE 'Documents\UOAscension-IA\ClassicUO-Client')
)
$ErrorActionPreference = 'Stop'
$aqui = $PSScriptRoot
$uo = Split-Path -Parent $aqui
if (Get-Process -Name cuo -ErrorAction SilentlyContinue) { throw 'Cerra el cliente antes de desinstalar.' }
$manifiesto = Get-Content (Join-Path $aqui 'manifest.json') -Raw | ConvertFrom-Json
foreach ($a in @(Get-ChildItem -Path (Join-Path $Cliente 'bin') -Filter settings.json -Recurse -File -ErrorAction SilentlyContinue)) {
    $texto = [IO.File]::ReadAllText($a.FullName)
    if ($texto -match '"files_override"\s*:\s*"[^"]*uoa-armas[^"]*"') {
        $texto = [regex]::Replace($texto, '"files_override"\s*:\s*"[^"]*"', '"files_override": null')
        [IO.File]::WriteAllText($a.FullName, $texto)
        Write-Host "Cliente restaurado: $($a.FullName)"
    }
}
foreach ($archivo in $manifiesto.files) {
    $final = Join-Path $uo $archivo
    if (Test-Path $final) { Remove-Item $final }
}
$destino = Join-Path $uo 'uoa-armas'
if (Test-Path $destino) { Remove-Item $destino -Recurse }
Write-Host 'Listo. Los archivos del juego nunca se modificaron.'

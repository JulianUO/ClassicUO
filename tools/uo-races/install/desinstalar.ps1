# Deshace instalar.ps1: devuelve sus entradas de las copias y saca sus archivos sueltos. Las copias,
# sus lineas de la lista y files_override se quitan solo si no queda nada de otra instalacion.
param(
    [string]$Cliente = (Join-Path $env:USERPROFILE 'Documents\UOAscension-IA\ClassicUO-Client')
)
$ErrorActionPreference = 'Stop'
$aqui = $PSScriptRoot
$uo = Split-Path -Parent $aqui
if (Get-Process -Name cuo, ClassicUO -ErrorAction SilentlyContinue) { throw 'Cerra el cliente antes de desinstalar.' }
$manifiesto = Get-Content (Join-Path $aqui 'manifest.json') -Raw | ConvertFrom-Json
$destino = Join-Path $uo 'uoa-armas'
$lista = Join-Path $destino 'uofiles_override.txt'
$compartidos = 'anim5.mul', 'anim5.idx', 'Bodyconv.def', 'mobtypes.txt', 'hues.mul'
$latin1 = [Text.Encoding]::GetEncoding(28591)

# animaciones: las entradas propias vuelven a ser las del juego (vacias si el juego no llega hasta ahi)
$copia = Join-Path $destino 'anim5.idx'
if (Test-Path $copia) {
    $original = [IO.File]::ReadAllBytes((Join-Path $uo 'anim5.idx'))
    $idx = [IO.File]::Open($copia, 'Open', 'ReadWrite')
    try {
        foreach ($raza in $manifiesto.races) {
            $primero = (35000 + ($raza.anim5 - 400) * 175) * 12
            for ($i = 0; $i -lt 175 * 12; $i++) {
                if ($primero + $i -ge $idx.Length) { break }
                $idx.Position = $primero + $i
                if ($primero + $i -lt $original.Length) { $idx.WriteByte($original[$primero + $i]) }
                else { $idx.WriteByte(255) }
            }
        }
        # si lo agregado al final del indice quedo vacio, vuelve al largo original
        if ($idx.Length -gt $original.Length) {
            $cola = New-Object byte[] ($idx.Length - $original.Length)
            $idx.Position = $original.Length
            [void]$idx.Read($cola, 0, $cola.Length)
            if (-not ($cola | Where-Object { $_ -ne 255 } | Select-Object -First 1)) { $idx.SetLength($original.Length) }
        }
    }
    finally { $idx.Dispose() }
}

# tono de piel
$copia = Join-Path $destino 'hues.mul'
if (Test-Path $copia) {
    $dato = New-Object byte[] 88
    $origen = [IO.File]::OpenRead((Join-Path $uo 'hues.mul'))
    try { $origen.Position = $manifiesto.hue.offset; [void]$origen.Read($dato, 0, 88) }
    finally { $origen.Dispose() }
    $salida = [IO.File]::Open($copia, 'Open', 'ReadWrite')
    try { $salida.Position = $manifiesto.hue.offset; $salida.Write($dato, 0, 88) }
    finally { $salida.Dispose() }
}

# lineas de cuerpos nuevos
$cuerpos = @($manifiesto.races | Where-Object { $_.hue } | ForEach-Object { "$($_.body)" })
foreach ($nombre in 'Bodyconv.def', 'mobtypes.txt') {
    $copia = Join-Path $destino $nombre
    if (Test-Path $copia) {
        $resto = @([IO.File]::ReadAllLines($copia, $latin1) | Where-Object { ($_.Trim() -split '\s+')[0] -notin $cuerpos })
        [IO.File]::WriteAllLines($copia, [string[]]$resto, $latin1)
    }
}

# si todo quedo igual a lo del juego, no hay nada de nadie en las copias
$ajeno = $false
foreach ($nombre in 'anim5.idx', 'hues.mul') {
    $copia = Join-Path $destino $nombre
    if ((Test-Path $copia) -and
        (Get-FileHash $copia).Hash -ne (Get-FileHash (Join-Path $uo $nombre)).Hash) { $ajeno = $true }
}
foreach ($nombre in 'Bodyconv.def', 'mobtypes.txt') {
    $copia = Join-Path $destino $nombre
    if (Test-Path $copia) {
        $antes = @([IO.File]::ReadAllLines((Join-Path $uo $nombre), $latin1) | Where-Object { $_.Trim() }) -join "`n"
        $ahora = @([IO.File]::ReadAllLines($copia, $latin1) | Where-Object { $_.Trim() }) -join "`n"
        if ($antes -cne $ahora) { $ajeno = $true }
    }
}

# races.def es solo nuestro; lo compartido sale solo si no lo usa nadie mas
$sacar = @('races.def')
if ($ajeno) { Write-Host 'Las copias tienen cosas de otra instalacion; quedan puestas.' }
else { $sacar += $compartidos }

$quedan = @()
if (Test-Path $lista) {
    $quedan = @([IO.File]::ReadAllLines($lista) | Where-Object { $_.Split('=')[0] -notin $sacar })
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
foreach ($nombre in $sacar) {
    $copia = Join-Path $destino $nombre
    if (Test-Path $copia) { Remove-Item $copia }
}
foreach ($archivo in $manifiesto.gumps) {
    $final = Join-Path $uo $archivo
    if (Test-Path $final) { Remove-Item $final }
}
if ((Test-Path $destino) -and -not (Get-ChildItem $destino -Force)) { Remove-Item $destino }
Write-Host 'Listo. Los archivos del juego nunca se modificaron.'

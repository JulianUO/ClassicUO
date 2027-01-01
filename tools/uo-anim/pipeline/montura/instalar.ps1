# Instala la montura sin modificar los archivos del juego:
#  - la agrega a las copias de anim.mul, anim.idx y tiledata.mul en <UO>\uoa-armas
#    (si ya existen, por otra instalacion, se conserva lo que tengan)
#  - en cada settings.json del cliente, files_override apunta a esas copias
param(
    [string]$Cliente = (Join-Path $env:USERPROFILE 'Documents\UOAscension-IA\ClassicUO-Client')
)
$ErrorActionPreference = 'Stop'
$aqui = $PSScriptRoot
$uo = Split-Path -Parent $aqui
$destino = Join-Path $uo 'uoa-armas'

if (Get-Process -Name cuo -ErrorAction SilentlyContinue) { throw 'Cerra el cliente antes de instalar.' }
$manifiesto = Get-Content (Join-Path $aqui 'manifest.json') -Raw | ConvertFrom-Json

$ajustes = @(Get-ChildItem -Path (Join-Path $Cliente 'bin') -Filter settings.json -Recurse -File -ErrorAction SilentlyContinue)
if ($ajustes.Count -eq 0) { throw "No encontre settings.json en $Cliente\bin. Usa: instalar.ps1 -Cliente <carpeta del cliente>" }

New-Item -ItemType Directory -Force -Path $destino | Out-Null
$copias = @{}
foreach ($nombre in 'anim.mul', 'anim.idx', 'tiledata.mul') {
    $copia = Join-Path $destino $nombre
    if (-not (Test-Path $copia)) {
        Write-Host "Copiando $nombre..."
        # a un .tmp primero: una copia cortada a medias no pasa por buena la proxima vez
        Copy-Item (Join-Path $uo $nombre) "$copia.tmp" -Force
        Move-Item "$copia.tmp" $copia
    }
    (Get-Item $copia).IsReadOnly = $false
    $copias[$nombre] = $copia
}

# animacion: 65 bloques (13 acciones x 5 orientaciones) al final de anim.mul
$vd = [IO.File]::ReadAllBytes((Join-Path $aqui 'anim.vd'))
$idx = [IO.File]::Open($copias['anim.idx'], 'Open', 'ReadWrite')
$mul = [IO.File]::Open($copias['anim.mul'], 'Open', 'ReadWrite')
try {
    $escribir = New-Object IO.BinaryWriter($idx)
    $primero = (22000 + ($manifiesto.body - 200) * 65) * 12
    if ($idx.Length -lt $primero + 65 * 12) { throw 'anim.idx es mas corto de lo esperado' }
    # al reinstalar, un cuadro que entra donde estaba el anterior se escribe ahi: la copia no crece
    $delJuego = (Get-Item (Join-Path $uo 'anim.mul')).Length
    $leer = New-Object IO.BinaryReader($idx)
    for ($i = 0; $i -lt 65; $i++) {
        $desde = [BitConverter]::ToInt32($vd, 4 + $i * 12)
        $largo = [BitConverter]::ToInt32($vd, 8 + $i * 12)
        $idx.Position = $primero + $i * 12
        $antes = $leer.ReadInt32()
        $cabia = $leer.ReadInt32()
        $idx.Position = $primero + $i * 12
        $mul.Position = if ($antes -ge $delJuego -and $cabia -ge $largo) { $antes } else { $mul.Length }
        if ($desde -lt 0 -or $largo -le 0) {
            $escribir.Write([int]-1); $escribir.Write([int]-1); $escribir.Write([int]-1)
            continue
        }
        $escribir.Write([int]$mul.Position); $escribir.Write([int]$largo); $escribir.Write([int]0)
        $mul.Write($vd, $desde, $largo)
    }
    $escribir.Flush()
}
finally {
    $mul.Dispose()
    $idx.Dispose()
}

# tiledata: el item de la montura
$td = [IO.File]::Open($copias['tiledata.mul'], 'Open', 'ReadWrite')
try {
    $datos = [Convert]::FromBase64String($manifiesto.tile)
    $td.Position = $manifiesto.tileOffset
    $td.Write($datos, 0, $datos.Length)
}
finally { $td.Dispose() }

# la lista es compartida: se cambian solo las lineas propias y las demas quedan
$lista = Join-Path $destino 'uofiles_override.txt'
$lineas = @()
if (Test-Path $lista) {
    $lineas = @([IO.File]::ReadAllLines($lista) | Where-Object { $_.Split('=')[0] -notin $copias.Keys })
}
$lineas += @($copias.Keys | Sort-Object | ForEach-Object { "$_=$($copias[$_])" })
[IO.File]::WriteAllLines($lista, [string[]]$lineas)

$valor = '"files_override": "' + $lista.Replace('\', '\\') + '"'
foreach ($a in $ajustes) {
    $texto = [IO.File]::ReadAllText($a.FullName)
    if ($texto -notmatch '"files_override"\s*:\s*(null|"[^"]*")') {
        Write-Warning "$($a.FullName) no tiene files_override; no lo toque."
        continue
    }
    $actual = $Matches[1]
    if ($actual -ne 'null' -and $actual -ne '""' -and $actual -notmatch 'uoa-armas') {
        Write-Warning "$($a.FullName) ya usa otro files_override ($actual); no lo toque."
        continue
    }
    $respaldo = "$($a.FullName).antes-armas"
    if (-not (Test-Path $respaldo)) { Copy-Item $a.FullName $respaldo }
    $texto = [regex]::Replace($texto, '"files_override"\s*:\s*(null|"[^"]*")', { $valor })
    [IO.File]::WriteAllText($a.FullName, $texto)
    Write-Host "Cliente configurado: $($a.FullName)"
}
Write-Host "Listo: $($manifiesto.name). Abri el cliente como siempre."

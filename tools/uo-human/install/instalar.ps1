# Instala las armas nuevas sin modificar los archivos del juego:
#  - copias de anim.mul, anim.idx y tiledata.mul con el arma agregada, en <UO>\uoa-armas
#    (compartidas con otros instaladores: se crean si faltan y cada uno escribe solo lo suyo)
#  - gump y arte del suelo como archivos sueltos en <UO>\Gumps y <UO>\Art\Statics
#  - en cada settings.json del cliente, files_override apuntando a las copias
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
    # una copia que ya existe puede tener cosas de otro instalador: no se pisa
    if (-not (Test-Path $copia)) {
        Write-Host "Copiando $nombre..."
        Copy-Item (Join-Path $uo $nombre) "$copia.tmp" -Force
        (Get-Item "$copia.tmp").IsReadOnly = $false
        Move-Item "$copia.tmp" $copia
    }
    $copias[$nombre] = $copia
}

# animacion: 175 bloques (35 acciones x 5 orientaciones) al final de anim.mul
$vd = [IO.File]::ReadAllBytes((Join-Path $aqui 'anim.vd'))
$idx = [IO.File]::Open($copias['anim.idx'], 'Open', 'ReadWrite')
$mul = [IO.File]::Open($copias['anim.mul'], 'Open', 'ReadWrite')
try {
    $escribir = New-Object IO.BinaryWriter($idx)
    $primero = (35000 + ($manifiesto.anim - 400) * 175) * 12
    if ($idx.Length -lt $primero + 175 * 12) { throw 'anim.idx es mas corto de lo esperado' }
    $mul.Position = $mul.Length
    for ($i = 0; $i -lt 175; $i++) {
        $desde = [BitConverter]::ToInt32($vd, 4 + $i * 12)
        $largo = [BitConverter]::ToInt32($vd, 8 + $i * 12)
        $idx.Position = $primero + $i * 12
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

# tiledata: un registro por item nuevo
$td = [IO.File]::Open($copias['tiledata.mul'], 'Open', 'ReadWrite')
try {
    foreach ($t in $manifiesto.tiles) {
        $datos = [Convert]::FromBase64String($t.data)
        $td.Position = $t.offset
        $td.Write($datos, 0, $datos.Length)
    }
}
finally { $td.Dispose() }

foreach ($archivo in $manifiesto.files) {
    $final = Join-Path $uo $archivo
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $final) | Out-Null
    Copy-Item (Join-Path $aqui $archivo) $final -Force
}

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

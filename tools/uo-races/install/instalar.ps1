# Instala las razas sin modificar los archivos del juego:
#  - copias de anim5.mul, anim5.idx, Bodyconv.def, mobtypes.txt y hues.mul con lo nuevo, en <UO>\uoa-armas
#  - races.def (que tono de piel se dibuja como orco), en la misma carpeta
#  - gumps de paperdoll como archivos sueltos en <UO>\Gumps
#  - en cada settings.json del cliente, files_override apuntando a las copias
# La carpeta uoa-armas, sus copias y la lista de files_override se comparten con los otros instalables
# (armas, criaturas): una copia se crea solo si falta y cada instalador escribe solo lo suyo.
param(
    [string]$Cliente = (Join-Path $env:USERPROFILE 'Documents\UOAscension-IA\ClassicUO-Client')
)
$ErrorActionPreference = 'Stop'
$aqui = $PSScriptRoot
$uo = Split-Path -Parent $aqui
$destino = Join-Path $uo 'uoa-armas'

if (Get-Process -Name cuo, ClassicUO -ErrorAction SilentlyContinue) { throw 'Cerra el cliente antes de instalar.' }
$manifiesto = Get-Content (Join-Path $aqui 'manifest.json') -Raw | ConvertFrom-Json

$ajustes = @(Get-ChildItem -Path (Join-Path $Cliente 'bin') -Filter settings.json -Recurse -File -ErrorAction SilentlyContinue)
if ($ajustes.Count -eq 0) { throw "No encontre settings.json en $Cliente\bin. Usa: instalar.ps1 -Cliente <carpeta del cliente>" }

New-Item -ItemType Directory -Force -Path $destino | Out-Null
$copias = @{}
foreach ($nombre in 'anim5.mul', 'anim5.idx', 'Bodyconv.def', 'mobtypes.txt', 'hues.mul') {
    $copia = Join-Path $destino $nombre
    # una copia que ya existe puede tener cosas de otro instalador: no se pisa
    if (-not (Test-Path $copia)) {
        Write-Host "Copiando $nombre..."
        Copy-Item (Join-Path $uo $nombre) "$copia.tmp" -Force
        (Get-Item "$copia.tmp").IsReadOnly = $false
        Move-Item "$copia.tmp" $copia
    }
    $copias[$nombre.ToLower()] = $copia
}

# animaciones: 175 bloques por raza (35 acciones x 5 orientaciones) al final de anim5.mul
$idx = [IO.File]::Open($copias['anim5.idx'], 'Open', 'ReadWrite')
$mul = [IO.File]::Open($copias['anim5.mul'], 'Open', 'ReadWrite')
try {
    $escribir = New-Object IO.BinaryWriter($idx)
    foreach ($raza in $manifiesto.races) {
        $vd = [IO.File]::ReadAllBytes((Join-Path $aqui $raza.vd))
        $primero = (35000 + ($raza.anim5 - 400) * 175) * 12
        # el indice se alarga con entradas vacias si el cuerpo nuevo cae despues del final
        if ($idx.Length -lt $primero) {
            $idx.Position = $idx.Length
            $vacios = New-Object byte[] ($primero - $idx.Length)
            for ($i = 0; $i -lt $vacios.Length; $i++) { $vacios[$i] = 255 }
            $idx.Write($vacios, 0, $vacios.Length)
        }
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
}
finally {
    $mul.Dispose()
    $idx.Dispose()
}

# orcos: cuerpos nuevos (a que bloque de anim5 van y de que tipo son) y el tono de piel que los elige
$nuevos = @($manifiesto.races | Where-Object { $_.hue })
# Latin-1 deja iguales los bytes de las lineas que no son nuestras
$latin1 = [Text.Encoding]::GetEncoding(28591)
function Agregar([string]$archivo, [string[]]$propias) {
    $cuerpos = @($nuevos | ForEach-Object { "$($_.body)" })
    $resto = @([IO.File]::ReadAllLines($archivo, $latin1) | Where-Object { ($_.Trim() -split '\s+')[0] -notin $cuerpos })
    [IO.File]::WriteAllLines($archivo, [string[]]($resto + $propias), $latin1)
}
Agregar $copias['bodyconv.def'] @($nuevos | ForEach-Object { "$($_.body)`t-1`t-1`t-1`t$($_.anim5)" })
Agregar $copias['mobtypes.txt'] @($nuevos | ForEach-Object { "$($_.body)`tHUMAN`t20000" })
$razas = Join-Path $destino 'races.def'
[IO.File]::WriteAllLines($razas, [string[]]@($nuevos | ForEach-Object { "400 $($_.hue) $($_.body) $($_.gump)" }))
$copias['races.def'] = $razas

# tono de piel palido para el elfo
$tono = [Convert]::FromBase64String($manifiesto.hue.data)
$hues = [IO.File]::Open($copias['hues.mul'], 'Open', 'ReadWrite')
try {
    $hues.Position = $manifiesto.hue.offset
    $hues.Write($tono, 0, $tono.Length)
}
finally { $hues.Dispose() }

foreach ($archivo in $manifiesto.gumps) {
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

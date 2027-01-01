# Auras de monturas y criaturas

El cliente dibuja el aura calculándola sobre los frames reales de la animación, en píxeles de juego.
No hay arte nuevo ni shaders, y sirve para cualquier cuerpo: monturas originales, monturas nuevas y
bosses.

## Las auras y los niveles

| id | nombre   | id | nombre   |
|----|----------|----|----------|
| 1  | brasa    | 5  | sagrada  |
| 2  | escarcha | 6  | tormenta |
| 3  | miasma   | 7  | sangre   |
| 4  | sombra   |    |          |

Nivel 1: tono y borde de luz. Nivel 2: suma halo y suelo. Nivel 3: suma el efecto principal.
Nivel 4: el aura completa. Nivel 5: "suprema", pensada para bosses (más alcance, columnas, onda en
el piso y más partículas).

## Probar en el cliente (sin server)

    -aura brasa 4            sobre tu personaje; si estás montado, va a la montura
    -aura sombra 5 last      sobre el último objetivo (un boss, otro jugador)
    -aura no [last]          quita la de prueba y vuelve a valer lo que diga el server
    -aura list | reload | on | off

`-aura off` las apaga todas y queda guardado en el perfil (`ShowMobileAuras`).

## Desde el server

Paquete `0xFE`, comando `0x0021`, longitud 12:

    [0xFE][0x000C][0x0021][serial u32][aura u8][nivel u8][flags u8]

- `serial`: el personaje sobre el que se dibuja. Una montura suelta tiene el suyo; con jinete, se manda
  al serial del jinete (y también al de la montura, para que al desmontar no haya corte).
- `aura` o `nivel` en 0: la quita.
- `flags` bit 0: de montura, se muestra solo mientras se lo ve montado.

El aura es fija: es parte de la criatura y no tiene animación de entrada. El server la repite cada 2 s
y avisa cuando se la quitan; el cliente solo la olvida si pasa un minuto sin noticias.

El script de Sphere es `custom/uoa_auras.scp`: `TAG.AURA` y `TAG.AURA_LV` en la criatura, los comandos de
GM `.aura` y `.aurafija`, y dos líneas en `sphere_events_players.scp` (`@LogIn` y `@Mount`).

## Cambiar o agregar auras

Las de fábrica están en `Data/Client/auras.json`. Para cambiarlas sin compilar, poner una lista
`"auras"` en cualquier `.json` dentro de `<UO>\uoa-custom` (o de una subcarpeta). Una entrada con el
mismo `name` reemplaza a la de fábrica. Después, `-aura reload`. Un id nuevo (8 en adelante) también
hay que declararlo como `aura_<nombre>` en el script del server.

    {
      "auras": [
        {
          "id": 1, "name": "brasa",
          "tint": ["#160a08", "#522212", "#ba6228"], "amount": 0.6, "rim": "#ec8c2c",
          "effects": [
            { "type": "ground", "color": "#96380e", "alpha": 0.45 },
            { "type": "flames", "colors": ["#60160a", "#aa340e", "#dc6818", "#eeb03e"], "height": 17 }
          ]
        }
      ]
    }

Tipos de efecto: `ground`, `halo`, `flames`, `rays`, `mist`, `cloud`, `smoke`, `ghosts`, `bolts`,
`veins`, `embers`, `snow`, `bubbles`, `sparks`, `motes`, `drips`.

Para hacer una nueva desde una imagen, con muestra sin abrir el juego: `tools/flujos/aura.md`.

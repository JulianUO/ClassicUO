# uo-races: elves and orcs on the human body

Races that fit every human wearable, built from the client's own human (body 400) by changing the skin ramp,
the head and the build. No game art belongs in this repository: everything is read from your client folder.

| race | build | in the game |
| --- | --- | --- |
| elf of Lorien | slim | replaces the art of the client's elf (body 605, male) |
| orc of Mordor | strong | a human with skin hue 1803, drawn as body 1904 |
| Uruk-hai | strong | a human with skin hue 1144, drawn as body 1905 |

The orcs stay humans for the server (Sphere only treats humans, elves and gargoyles as players when it picks
attack and cast animations, so a new body id would fight with animal actions). The client tells them apart by
`races.def` (`server_body hue draw_body gump`, read through `files_override`, see `RaceLooks.cs`).

## Build

    UO_DIR=<client folder> UO_BASE=<base.json from tools/uo-human> python3 pack.py --out razas

Needs Python 3, numpy, scipy and Pillow. The output is the same on every run.

- `body.py` composes every frame of the 35 actions and 5 stored facings; `shape.py` widens or slims it,
  `head.py` draws the new heads with the game's camera, turned as the spine turns.
- `face.py` and `race.py` make the paperdoll gumps. `encode.py` writes `.vd` blocks and loose gumps.
- The head light (`body.HEAD_LIGHT`) is fitted to the shading of the original human's head: from the front and
  above, not from one side.

## Install

Copy the output folder into the client folder and run `Instalar.bat`. It never modifies the game's files: it
works on copies in `<UO>\uoa-armas`, shared with the other installers (a copy is made only if missing, each
installer writes only its own entries, and `Desinstalar.bat` removes the copies and `files_override` only when
nothing of anyone else's is left). `sphere/uoa_razas.scp` goes in `SphereServer\scripts\custom\`.

Female versions are not made.

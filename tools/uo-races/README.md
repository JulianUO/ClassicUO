# uo-races: preliminary elves and orcs on the human body

Work in progress: preview sheets only, nothing installs into the game yet.

A race is the client's own human body with another skin ramp and another head, so
every human wearable fits it. Heads are distance fields (`head.py`) rendered with the
game's camera for the five stored facings; elf ears on the paperdoll are hand-placed.

    UO_DIR=<client folder> UO_BASE=<base.json from tools/uo-human> python3 sheets.py

Needs Python 3, numpy and Pillow. No game art belongs in this repository.

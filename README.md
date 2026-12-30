# Dobble generator

Upload your images and get a Dobble deck where any two cards share exactly one symbol.
A small Flask server behind one shared password; everyone signed in edits the same deck.

## Development

Needs [uv](https://docs.astral.sh/uv/).

    cp .env.example .env     # then set DOBBLE_PASSWORD
    uv run python -m unittest
    uv run --env-file .env flask --app dobble.web run --debug --no-debugger

In Paseo, start the `web` service instead (see `paseo.json`). Keep `--no-debugger`:
Flask's debugger can run code, and the dev service is reachable from outside this machine.

Images and settings are stored in `data/`.

## Production

Every push to `main` runs the tests, then `scripts/image.sh --push`: it builds
`ghcr.io/neikow/dobble-generator:latest`, starts it with production's restrictions, tries it and
publishes it. Once a new version is deployed, open pages reload themselves. When GitHub Actions
is unavailable, run the tests and the script by hand.

The image listens on 8080, stores everything in `/data` and needs `DOBBLE_PASSWORD`. Put it
behind an HTTPS proxy that sets `X-Forwarded-For` and `X-Forwarded-Proto`. Keep it to one server
process: changes are guarded and announced within it.

## Printing

On the Cards page, add a back image if you want one, then choose the paper (ISO, or custom in
cm), the card diameter (cm), the cutting tolerance (space between cards, mm) and the page
margin (mm). The PDF fits as many cards as it can on each sheet, in a grid or in staggered
rows, whichever holds more. Print it at 100%, on both sides if there is a back,
flipped on the long edge.

Backs are printed past the cut by half the tolerance, 3 mm at most, so set a tolerance of a
few millimeters. Colors are converted to CMYK for FOGRA39, the usual European standard for
coated paper; its profile is in `dobble/profiles`. Slots without a photo print as numbered colors.

## How it works

Changes appear at once for everyone. Each open page listens to `/events` (server-sent events),
which sends a new revision after every change; the page then fetches itself and applies the
differences ([Idiomorph](https://github.com/bigskysoftware/idiomorph), in `static/vendor`),
leaving half-typed text alone.

Images fill numbered slots, and the deck is built from slot numbers. The seed and the
number of symbols per card alone decide the deck, so adding an image never reshuffles it.
Empty slots show a numbered color. Each slot can hold an idea, a note on which photo to
look for; bulk uploads fill slots without an idea first. Dragging a slot onto another swaps the two,
so no other symbol on the cards changes.

The Collection page gathers photos and ideas; the Cards page has the seed, the card size, printing
and the deck. Categories group the slots on the Collection page only. A slot keeps its number when it moves to another
category, and deleting a category keeps its photos and ideas.

| Symbols per card | Images needed = cards |
|---|---|
| 3 | 7 |
| 4 | 13 |
| 5 | 21 |
| 6 | 31 |
| 8 (retail Dobble) | 57 |
| 9 | 73 |
| 10 | 91 |

A full deck with 7 symbols per card is mathematically impossible.

**Reporting a bug:** note the seed, the symbols per card and the card numbers.
`uv run python -m dobble --seed 42 --per-card 8` prints that same deck as text.

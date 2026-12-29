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

Images and settings are stored in `data/`. Run a single server process.

## How it works

Images fill numbered slots, and the deck is built from slot numbers. The seed and the
number of symbols per card alone decide the deck, so adding an image never reshuffles it.
Empty slots show a numbered color. Each slot can hold an idea, a note on which photo to
look for; bulk uploads fill slots without an idea first. Dragging a slot onto another swaps the two,
so no other symbol on the cards changes.

The Collection page gathers photos and ideas; the Cards page has the seed, the card size and
the deck. Categories group the slots on the Collection page only. A slot keeps its number when it moves to another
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

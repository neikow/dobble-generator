"""The one shared project, on disk: image files plus state.json.

Images live in numbered slots, and the deck is made of slot numbers. So the seed and
card size alone decide the deck, and adding or removing an image never reshuffles it.
A slot can also hold an idea: a note on which photo to look for. It stays with the slot.
Categories only group slots on the page; they have no effect on the cards.
"""

import json
import os
import threading
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from .deck import symbols_needed
from .images import ImageError, Processed

DEFAULT_CATEGORIES = ("Friends", "Family", "Random")
DEFAULTS = {"seed": 42, "per_card": 8, "slots": []}


@dataclass(frozen=True)
class SlotImage:
    id: str
    name: str
    width: int
    height: int
    reach: float


@dataclass(frozen=True)
class State:
    seed: int
    per_card: int
    slots: tuple[SlotImage | None, ...]
    ideas: dict[int, str] = field(default_factory=dict)
    categories: tuple[str, ...] = DEFAULT_CATEGORIES
    slot_categories: dict[int, str] = field(default_factory=dict)  # slots without one are absent
    back: SlotImage | None = None  # printed on the back of every card

    def image(self, slot: int) -> SlotImage | None:
        return self.slots[slot] if slot < len(self.slots) else None


class Store:
    """Safe for threads in one process; don't run several server processes."""

    def __init__(self, root: Path):
        self.root = root
        self.images = root / "images"
        self.images.mkdir(parents=True, exist_ok=True)
        self._file = root / "state.json"
        self._lock = threading.Lock()
        self._changed = threading.Condition()

    def load(self) -> State:
        raw = json.loads(self._file.read_text("utf-8")) if self._file.exists() else DEFAULTS
        slots = tuple(SlotImage(**s) if s else None for s in raw["slots"])
        # JSON turns number keys into text.
        ideas, slot_categories = (
            {int(slot): text for slot, text in raw.get(key, {}).items()}
            for key in ("ideas", "slot_categories")
        )
        categories = tuple(raw.get("categories", DEFAULT_CATEGORIES))
        back = SlotImage(**raw["back"]) if raw.get("back") else None
        return State(raw["seed"], raw["per_card"], slots, ideas, categories, slot_categories, back)

    def load_with_files(self) -> tuple[State, dict[str, bytes]]:
        """Also read every image file, by image id, before anyone can delete one."""
        with self._lock:
            state = self.load()
            images = [image for image in (*state.slots, state.back) if image]
            return state, {image.id: self.path(image.id).read_bytes() for image in images}

    def _save(self, state: State) -> None:
        temp = self._file.with_suffix(".tmp")
        temp.write_text(json.dumps(asdict(state), indent=2), "utf-8")
        os.replace(temp, self._file)
        with self._changed:
            self._changed.notify_all()

    def revision(self) -> str:
        """Differs after every change. Read from the file, so it survives a restart."""
        try:
            stat = self._file.stat()
        except FileNotFoundError:
            return "0"
        return f"{stat.st_ino}-{stat.st_mtime_ns}"

    def wait_for_change(self, revision: str, timeout: float) -> str:
        """Return the current revision once it isn't `revision` any more, or after `timeout`."""
        with self._changed:
            self._changed.wait_for(lambda: self.revision() != revision, timeout)
        return self.revision()

    def path(self, image_id: str) -> Path:
        return self.images / f"{image_id}.webp"

    def set_deck(self, seed: int, per_card: int) -> None:
        with self._lock:
            self._save(replace(self.load(), seed=seed, per_card=per_card))

    def set_idea(self, slot: int, idea: str) -> None:
        with self._lock:
            state = self.load()
            ideas = {**state.ideas, slot: idea}
            if not idea:
                del ideas[slot]
            self._save(replace(state, ideas=ideas))

    def add(self, name: str, image: Processed, slot: int | None = None) -> int:
        """Put the image in `slot`, or in a free one if not given. Return the slot."""
        with self._lock:
            state = self.load()
            for number, existing in enumerate(state.slots):
                if existing and existing.id == image.id:
                    raise ImageError(f"already uploaded as #{number} ({existing.name})")
            if slot is None:
                slot = _free_slot(state)
            elif state.image(slot):
                raise ImageError(f"#{slot} already has a photo, reload the page to see it")
            slots = list(state.slots)
            slots += [None] * (slot + 1 - len(slots))
            slots[slot] = SlotImage(image.id, name, image.width, image.height, image.reach)
            self.path(image.id).write_bytes(image.webp)
            self._save(replace(state, slots=tuple(slots)))
            return slot

    def remove(self, image_id: str) -> None:
        """Empty the image's slot. Its idea stays."""
        with self._lock:
            state = self.load()
            slots = [None if s and s.id == image_id else s for s in state.slots]
            if slots == list(state.slots):
                return
            self._save(replace(state, slots=_trimmed(slots)))
            self.path(image_id).unlink(missing_ok=True)

    def set_back(self, name: str, image: Processed) -> None:
        """Replace the back of the cards."""
        # Its own id, and so its own file: the same picture may also be in a slot.
        back = SlotImage(f"back-{image.id}", name, image.width, image.height, image.reach)
        with self._lock:
            state = self.load()
            self.path(back.id).write_bytes(image.webp)
            self._save(replace(state, back=back))
            if state.back and state.back.id != back.id:
                self.path(state.back.id).unlink(missing_ok=True)

    def remove_back(self) -> None:
        with self._lock:
            state = self.load()
            if state.back:
                self._save(replace(state, back=None))
                self.path(state.back.id).unlink(missing_ok=True)

    def swap(self, a: int, b: int, seen: tuple[str, str]) -> bool:
        """Exchange two slots, ideas included.

        `seen` holds the image ids ("" if none) the user saw in a and b. If they are out
        of date, do nothing and return False rather than move the wrong photo.
        """
        with self._lock:
            state = self.load()
            images = state.image(a), state.image(b)
            if tuple(image.id if image else "" for image in images) != seen:
                return False
            slots = list(state.slots)
            slots += [None] * (max(a, b) + 1 - len(slots))
            slots[a], slots[b] = slots[b], slots[a]
            other = {a: b, b: a}
            ideas = {other.get(slot, slot): idea for slot, idea in state.ideas.items()}
            self._save(replace(state, slots=_trimmed(slots), ideas=ideas))
            return True

    def add_category(self, name: str) -> None:
        """Do nothing if it exists already, whatever its capitals."""
        with self._lock:
            state = self.load()
            if name.casefold() not in (existing.casefold() for existing in state.categories):
                self._save(replace(state, categories=(*state.categories, name)))

    def delete_category(self, name: str) -> None:
        """Its slots keep their photos and ideas, and end up without a category."""
        with self._lock:
            state = self.load()
            categories = tuple(c for c in state.categories if c != name)
            kept = {slot: c for slot, c in state.slot_categories.items() if c != name}
            self._save(replace(state, categories=categories, slot_categories=kept))

    def move(self, slot: int, category: str, seen: str) -> bool:
        """Put a slot in a category ("" for none).

        Like swap(), refuse if the page was out of date: `seen` is the slot's image id.
        """
        with self._lock:
            state = self.load()
            image = state.image(slot)
            if (image.id if image else "") != seen:
                return False
            if category and category not in state.categories:
                return False
            slot_categories = {**state.slot_categories, slot: category}
            if not category:
                del slot_categories[slot]
            self._save(replace(state, slot_categories=slot_categories))
            return True


def _free_slot(state: State) -> int:
    """Avoid slots with an idea, since those wait for a particular photo.

    Then prefer slots without a category, so bulk uploads arrive unsorted.
    """
    total = symbols_needed(state.per_card)
    free = [slot for slot in range(total + len(state.slots) + 1) if not state.image(slot)]
    in_deck = [slot for slot in free if slot < total]
    without_idea = [slot for slot in in_deck if slot not in state.ideas]
    unsorted = [slot for slot in without_idea if slot not in state.slot_categories]
    return (unsorted or without_idea or in_deck or free)[0]


def _trimmed(slots: list[SlotImage | None]) -> tuple[SlotImage | None, ...]:
    while slots and slots[-1] is None:
        slots.pop()
    return tuple(slots)

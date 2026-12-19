"""Who is in a jam and who added each queued track. Lives in the desktop app, in memory only:
it goes away with the jam."""
import secrets
import time

HERE_SECONDS = 15   # a guest's page asks every second; a phone changing networks takes a few
MAX_PEOPLE = 20
MAX_WAITING = 20    # tracks of one guest in the queue at a time
MAX_NAME = 30


class JamRefused(ValueError):
    """The text is for the guest."""


class Person:
    def __init__(self, number, name, seen_at):
        self.id, self.name, self.seen_at = number, name, seen_at
        self.token = secrets.token_urlsafe(16)


class JamRoom:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.key = secrets.token_urlsafe(16)
        self.people = []
        self.control = False   # guests may pause and change tracks
        self.open = True       # new people may enter
        self.lending = False   # guests with Vostighard may send tracks of their own library
        self.added = []     # (number, track, person); a track is told apart by identity, not by id:
        self.numbers = 0    # the same one can be queued twice by different people

    def _number(self):
        self.numbers += 1
        return self.numbers

    def is_here(self, person):
        return self.clock() - person.seen_at < HERE_SECONDS

    def join(self, name):
        if not self.open:
            raise JamRefused("La jam está cerrada para gente nueva")
        name = " ".join("".join(c if c.isprintable() else " " for c in str(name)).split())[:MAX_NAME].strip()
        if not name:
            raise JamRefused("Poné tu nombre")
        if len(self.people) >= MAX_PEOPLE:
            absent = [p for p in self.people if not self.is_here(p)]
            if not absent:
                raise JamRefused("La jam está llena")
            self.people.remove(min(absent, key=lambda p: p.seen_at))
        taken = {p.name.casefold() for p in self.people if self.is_here(p)}
        free, n = name, 2
        while free.casefold() in taken:
            free, n = f"{name} {n}", n + 1
        person = Person(self._number(), free, self.clock())
        self.people.append(person)
        return person

    def person(self, token):
        found = next((p for p in self.people if p.token == token), None)
        if found is None:
            raise JamRefused("Entrá a la jam primero")
        return found

    def put_out(self, number):
        """Take a person out. Returns the tracks they had added."""
        tracks = [a[1] for a in self.added if a[2].id == number]
        self.people = [p for p in self.people if p.id != number]
        return tracks

    def check_control(self, token):
        self.person(token)
        if not self.control:
            raise JamRefused("Solo quien armó la jam maneja la música")

    def seen(self, tokens):
        for p in self.people:
            if p.token in tokens:
                p.seen_at = self.clock()

    def check_lending(self):
        if not self.lending:
            raise JamRefused("En esta jam no se pueden sumar temas de otra biblioteca")

    def check_adding(self, person, track, queue):
        """Raises JamRefused when this guest cannot add this track now."""
        if any(t["id"] == track["id"] for t in queue):
            raise JamRefused("Ese tema ya está en la cola")
        if sum(1 for t in queue if self.adder(t) is person) >= MAX_WAITING:
            raise JamRefused(f"Ya tenés {MAX_WAITING} temas en la cola: esperá a que suene alguno")

    def add(self, person, track, alive):
        """Remember who added it; alive: the tracks still worth remembering."""
        self.added = [a for a in self.added if any(a[1] is t for t in alive)]
        self.added.append((self._number(), track, person))

    def _entry(self, track):
        return next((a for a in self.added if a[1] is track), None)

    def adder(self, track):
        entry = self._entry(track)
        return entry[2] if entry else None

    def own_track(self, person, number):
        for n, track, who in self.added:
            if n == number and who is person:
                return track
        raise JamRefused("Solo podés sacar los temas que agregaste vos")

    def describe(self, track):
        """{entry, by, person}: all None if nobody in the jam added it."""
        number, _, person = self._entry(track) or (None, None, None)
        return {"entry": number, "by": person and person.name, "person": person and person.id}

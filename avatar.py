"""Draw a 16x16 pixel-art family icon from a few choices.

One person fills the icon; two people ("couple") get a smaller figure each, side by side.
Each grid is 16 rows; letters are colour roles, "." leaves what's underneath.
Roles: S skin, E eyes, L mouth, H hair, B beard (follows hair colour), F glasses, T top.
"""

import hashlib
import struct
import zlib

HAIR = (
    "hair",
    "Hair?",
    [
        ("l", "Long", None),
        ("s", "Short", None),
        ("b", "Bun", None),
        ("x", "Bald", None),
    ],
)
HAIR_COLOUR = (
    "hair_colour",
    "Hair colour?",
    [
        ("k", "Black", (30, 26, 26)),
        ("g", "Grey", (125, 125, 130)),
        ("w", "White", (232, 232, 236)),
    ],
)
FACE = (
    "face",
    "Face?",
    [
        ("p", "Plain", None),
        ("g", "Glasses", None),
        ("b", "Beard", None),
        ("c", "Glasses + beard", None),
        ("m", "Moustache", None),
    ],
)
SKIN = (
    "skin",
    "Skin?",
    [
        ("l", "Light", (232, 185, 150)),
        ("m", "Medium", (196, 130, 98)),
        ("t", "Tan", (176, 116, 86)),
        ("d", "Deep", (130, 82, 58)),
    ],
)
TOP = (
    "top",
    "Top colour?",
    [
        ("m", "Maroon", (150, 28, 48)),
        ("n", "Navy", (40, 50, 85)),
        ("g", "Green", (40, 120, 70)),
        ("y", "Mustard", (210, 160, 40)),
        ("p", "Purple", (110, 50, 140)),
        ("t", "Teal", (30, 130, 140)),
        ("w", "White", (215, 215, 222)),
    ],
)
BACKGROUND = (
    "background",
    "Background?",
    [
        ("p", "Pink", (245, 190, 205)),
        ("b", "Blue", (170, 205, 240)),
        ("m", "Mint", (180, 230, 200)),
        ("e", "Peach", (250, 205, 170)),
        ("l", "Lilac", (215, 195, 240)),
        ("y", "Yellow", (250, 235, 160)),
    ],
)
PERSON_STEPS: list = [HAIR, HAIR_COLOUR, FACE, SKIN, TOP]

EYES = (20, 16, 16)
MOUTH = (185, 75, 72)
FRAMES = (205, 160, 70)  # gold: dark frames merge with the eyes into a blindfold
BEARD = {"k": (90, 62, 50), "g": (125, 125, 130), "w": (232, 232, 236)}

SINGLE = {
    "base": [
        "................",
        "................",
        "................",
        "................",
        ".....SSSSSS.....",
        "....SSSSSSSS....",
        "...SSEESSEESS...",
        "...SSSSSSSSSS...",
        "....SSSSSSSS....",
        "....SSLLLLSS....",
        "....SSSSSSSS....",
        ".....SSSSSS.....",
        "......SSSS......",
        "..TTTTTSSTTTTT..",
        ".TTTTTTTTTTTTTT.",
        ".TTTTTTTTTTTTTT.",
    ],
    "hair": {
        "s": [
            "................",
            ".....H.HH.H.....",
            "....HHHHHHHH....",
            "...HHHHHHHHHH...",
            "...HH......HH...",
            "...H........H...",
        ],
        "l": [
            "................",
            ".....HHHHHH.....",
            "....HHHHHHHH....",
            "...HHHHHHHHHH...",
            "...HH......HH...",
            "..HH........HH..",
            "..HH........HH..",
            "..HH........HH..",
            "..HH........HH..",
            "..HH........HH..",
            "..HHH......HHH..",
            "..HHH......HHH..",
            ".HHH........HHH.",
            ".HH..........HH.",
            ".HH..........HH.",
            ".HH..........HH.",
        ],
        "b": [
            "......HHHH......",
            "......HHHH......",
            "....HHHHHHHH....",
            "...HHHHHHHHHH...",
            "...HH......HH...",
            "...H........H...",
        ],
        "x": [
            "................",
            "................",
            "................",
            ".....SSSSSS.....",
            "...HSSSSSSSSH...",
            "...H........H...",
        ],
    },
    "glasses": ["................"] * 6 + ["....FEEFFEEF....", ".....FF..FF....."],
    "beard": ["................"] * 9
    + ["....B......B....", "....BB....BB....", ".....BBBBBB....."],
    "moustache": ["................"] * 8 + [".....BBBBBB....."],
}

COUPLE = {  # 8 columns wide; the second person is drawn 8 pixels to the right
    "base": [
        "........",
        "........",
        "........",
        "........",
        "........",
        "..SSSS..",
        ".SSSSSS.",
        ".SESSES.",
        ".SSSSSS.",
        ".SSLLSS.",
        "..SSSS..",
        "...SS...",
        ".TTTTTT.",
        "TTTTTTTT",
        "TTTTTTTT",
        "TTTTTTTT",
    ],
    "hair": {
        "s": [
            "........",
            "........",
            "........",
            "..HHHH..",
            ".HHHHHH.",
            ".HH..HH.",
            ".H....H.",
        ],
        "l": [
            "........",
            "........",
            "........",
            "..HHHH..",
            ".HHHHHH.",
            "HHH..HHH",
            "HH....HH",
            "HH....HH",
            "HH....HH",
            "HH....HH",
            "HH....HH",
            "HH....HH",
            "HH....HH",
            "H......H",
            "H......H",
            "H......H",
        ],
        "b": [
            "........",
            "........",
            "...HH...",
            "..HHHH..",
            ".HHHHHH.",
            ".HH..HH.",
            ".H....H.",
        ],
        "x": [
            "........",
            "........",
            "........",
            "........",
            "..SSSS..",
            ".HSSSSH.",
            ".H....H.",
        ],
    },
    "glasses": ["........"] * 7 + [".FEFFEF."],
    "beard": ["........"] * 9 + [".B....B.", "..BBBB.."],
    "moustache": ["........"] * 8 + ["..BBBB.."],
}

STEP_KEYS = [key for key, _, _ in PERSON_STEPS]


def colour(step, code):
    return next(c for k, _, c in step[2] if k == code)


def _paint(img, grid, x0, palette):
    for y, row in enumerate(grid):
        for x, role in enumerate(row):
            if role in palette:
                img[y][x0 + x] = bytes(palette[role] + (255,))


def _person(img, person, shapes, x0):
    palette = {
        "S": colour(SKIN, person["skin"]),
        "E": EYES,
        "L": MOUTH,
        "F": FRAMES,
        "H": colour(HAIR_COLOUR, person["hair_colour"]),
        "B": BEARD[person["hair_colour"]],
        "T": colour(TOP, person["top"]),
    }
    layers = [shapes["base"], shapes["hair"][person["hair"]]]
    face = person["face"]
    if face in ("b", "c"):
        layers.append(shapes["beard"])
    if face == "m":
        layers.append(shapes["moustache"])
    if face in ("g", "c"):
        layers.append(shapes["glasses"])
    for grid in layers:
        _paint(img, grid, x0, palette)


def draw(people, background):
    """people: one or two dicts with keys STEP_KEYS (option codes). Returns a 16x16 RGBA image."""
    img = [[bytes(colour(BACKGROUND, background) + (255,))] * 16 for _ in range(16)]
    if len(people) == 1:
        _person(img, people[0], SINGLE, 0)
    else:
        for i, person in enumerate(people):
            _person(img, person, COUPLE, i * 8)
    return img


# A choice string holds one code per answer, e.g. "1lkpmmp" = one person, long black hair, ... pink.
COUNT = (
    "count",
    "One person or two?",
    [("1", "One person", None), ("2", "Two people", None)],
)
DEFAULT = {"hair": "s", "hair_colour": "k", "face": "p", "skin": "m", "top": "n"}


def steps(choices):
    return [COUNT] + PERSON_STEPS * (2 if choices[:1] == "2" else 1) + [BACKGROUND]


def valid(choices):
    s = steps(choices)
    return len(choices) <= len(s) and all(
        c in [k for k, _, _ in step[2]] for c, step in zip(choices, s)
    )


def from_choices(choices):
    """Draw a possibly unfinished choice string, filling unanswered questions with defaults."""
    count = 2 if choices[:1] == "2" else 1
    codes = choices[1:]
    people = []
    for i in range(count):
        mine = codes[i * 5 : (i + 1) * 5]
        people.append(
            {
                k: mine[j] if j < len(mine) else DEFAULT[k]
                for j, k in enumerate(STEP_KEYS)
            }
        )
    return draw(people, codes[count * 5] if len(codes) > count * 5 else "b")


def chunk(name, data):
    return (
        struct.pack(">I", len(data))
        + name
        + data
        + struct.pack(">I", zlib.crc32(name + data))
    )


def icon(sender, choices=None):
    if not choices:
        seed = hashlib.sha256(sender.encode()).digest()
        choices = "1" + "".join(
            step[2][b % len(step[2])][0]
            for step, b in zip(PERSON_STEPS + [BACKGROUND], seed)
        )
    if not valid(choices):
        raise ValueError("avatar")
    pixels = b"".join(b"\0" + b"".join(row) for row in from_choices(choices))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 16, 16, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(pixels))
        + chunk(b"IEND", b"")
    )

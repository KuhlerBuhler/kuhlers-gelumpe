"""Press panel keys over JTAG and read the display, on Korg's original 2.02 (red or blue) and builds on it.

    python3 press2.py [--model red|blue] install menu left show
    python3 press2.py --model blue update        # to SOFTWARE UPDATE "Are You Sure ?", writes nothing
    python3 press2.py --model blue confirm       # the yes: the firmware writes SYSTEM.VSB from the card into the flash

A stub at 0xC1000100 queues a key message into the panel queue from a task context and returns to the interrupted pc.
The addresses were found in Korg's 2.02 images (the red's match the Hacktribe build byte for byte) and are checked in the
emulator by tools/emu/jtag_keys_cases.py."""
import sys, time, struct, re
from jt import cmd, rd

STUB, MSG, FLAG = 0xC1000100, 0xC1000200, 0xC1000210
RETPC = STUB + 0xC0
IRQ_OFF, IRQ_RESTORE, PANEL_QUEUE, LCD = 0xC0000040, 0xC0000050, 0xC033E57C, 0xC031B310
MODELS = {
    "red": dict(QUEUE_PUT=0xC0024AFC, EVENT_SET=0xC0000E9C, IN_ISR=0xC06A2894, SCREENS=0xC03404C0, UPDATE_SCREEN=30),
    "blue": dict(QUEUE_PUT=0xC0020424, EVENT_SET=0xC0000CC4, IN_ISR=0xC0573C50, SCREENS=0xC03406B0, UPDATE_SCREEN=29),
}
# Screen numbers of Korg's screen manager: the DATA UTILITY page of the menu, the DATA UTILITY list. SOFTWARE UPDATE is
# its own screen (UPDATE_SCREEN): first "Now 2.02 / Next 2.02", MENU, then "Are You Sure ?" (the screen object's word at
# 0x30 goes from 0x10000 to 0x10100), MENU again starts it. Measured in the emulator, Korg's 2.02 red and blue.
DU_PAGE, DU_LIST, ASKING = 14, 15, 0x10100
KEYS = dict(rec=0, stop=1, play=2, tap=3, left=8, menu=9, shift=10, partdec=11, right=12, exit=13, write=14, partinc=15)
model = "red"


def build(m=None):
    a = MODELS[m or model]
    code, lits = [], []
    def ldr(rd_, val):
        lits.append(val); code.append(("ldr", rd_, len(lits) - 1))
    w = code.append
    w(0xE92D5FFF); w(0xE10F4000)
    ldr(12, IRQ_OFF); w(0xE12FFF3C); w(0xE1A05000)
    ldr(0, PANEL_QUEUE); ldr(1, MSG); ldr(12, a["QUEUE_PUT"]); w(0xE12FFF3C)
    w(0xE1A00005); ldr(12, IRQ_RESTORE); w(0xE12FFF3C)
    ldr(0, PANEL_QUEUE); w(0xE590101C); w(0xE5900008); ldr(12, a["EVENT_SET"]); w(0xE12FFF3C)
    ldr(1, FLAG); w(0xE5912000); w(0xE2822001); w(0xE5812000); w(0xE5810004)
    w(0xE128F004); w(0xE8BD5FFF); w(("ldrpc",))
    pool = STUB + 4 * len(code)
    out = []
    for i, c in enumerate(code):
        here = STUB + 4 * i
        if isinstance(c, int): out.append(c)
        elif c[0] == "ldr": out.append(0xE59F0000 | c[1] << 12 | (pool + 4 * c[2] - here - 8))
        else: out.append(0xE59FF000 | (RETPC - here - 8))
    out += lits
    assert STUB + 4 * len(out) <= RETPC
    return out


def get(r):
    found = re.search(r":\s*(0x[0-9a-f]+)", cmd(f"reg {r}"))
    if not found: raise SystemExit(f"Register {r} nicht lesbar.")
    return int(found.group(1), 16)


def u32(a):
    return struct.unpack("<I", rd(a, 4))[0]


def install():
    cmd("halt")
    for i, wv in enumerate(build()): cmd(f"mww {STUB + 4*i:#x} {wv:#x}")
    cmd(f"mww {FLAG:#x} 0"); cmd(f"mww {FLAG+4:#x} 0"); cmd("resume")


def inject(msg):
    for _ in range(200):
        cmd("halt")
        pc, cpsr = get("pc"), get("cpsr")
        if cpsr & 0xBF == 0x13 and 0xC0000000 <= pc < 0xC0200000 and u32(MODELS[model]["IN_ISR"]) == 0:
            before = u32(FLAG)
            cmd(f"mww {MSG:#x} {struct.unpack('<I', bytes(msg))[0]:#x}"); cmd(f"mww {MSG+4:#x} 0")
            cmd(f"mww {RETPC:#x} {pc:#x}")
            cmd(f"reg pc {STUB:#x}"); cmd("resume")
            for _ in range(50):
                time.sleep(0.02); cmd("halt"); n = u32(FLAG); ev = u32(FLAG + 4); cmd("resume")
                if n != before: return ev
            raise SystemExit("Der Tasten-Stub kam nicht zurück.")
        cmd("resume"); time.sleep(0.013)
    raise SystemExit("Kein freier Moment zum Tastendrücken gefunden.")


def press(k):
    a = inject([0, KEYS[k], 1, 0]); time.sleep(0.15); b = inject([0, KEYS[k], 0, 0]); time.sleep(0.6)
    return hex(a), hex(b)


def screen():
    """(number, word 0x30 of the screen object) of the screen the firmware shows, (None, None) before there is one."""
    cmd("halt")
    try:
        mgr = u32(MODELS[model]["SCREENS"])
        if not mgr: return None, None
        cur = u32(mgr + 0x20)
        return u32(mgr + 0x2C), (u32(cur + 0x30) if cur else None)
    finally:
        cmd("resume")


def to_question(press=press, screen=screen, say=print):
    """From the main screen to "SOFTWARE UPDATE / Are You Sure ?", checking the screen after each step (emulator, Korg's
    2.02 red and blue with a card: the DATA UTILITY list ends with SOFTWARE UPDATE, one step back from the first entry;
    without a card the list has no SOFTWARE UPDATE). Writes nothing: the next MENU (confirm()) starts the update.
    `say` gets one line per step. Returns None, or what went wrong."""
    say("  MENU: Menü öffnen")
    press("menu")
    seen = []
    for _ in range(40):
        n = screen()[0]
        if n == DU_PAGE: break
        seen.append(n)
        say(f"  EDIT <: eine Menüseite zurück (Bildschirm {n})")
        press("left")
    else:
        return f"DATA UTILITY nicht gefunden. Gesehene Bildschirme: {' '.join(map(str, seen))}"
    say("  DATA UTILITY erreicht. MENU: Liste öffnen")
    press("menu")
    if screen()[0] != DU_LIST: return "Die Liste von DATA UTILITY ging nicht auf."
    say("  EDIT <: auf SOFTWARE UPDATE (letzter Eintrag), MENU")
    press("left"); press("menu")
    if screen()[0] != MODELS[model]["UPDATE_SCREEN"]: return "SOFTWARE UPDATE ging nicht auf. Steckt die SD-Karte?"
    say("  SOFTWARE UPDATE zeigt die Versionen. MENU")
    press("menu")
    if screen() != (MODELS[model]["UPDATE_SCREEN"], ASKING): return "Die Frage \"Are You Sure ?\" kam nicht."
    say("  Frage \"Are You Sure ?\" ist da. Noch nichts geschrieben.")
    return None


STUCK = """Die Firmware läuft, kommt aber nicht über den Startbildschirm hinaus (das Display zeigt "00" oder nichts).
Meist wartet sie auf das Bedienfeld: das Flachbandkabel C272 zwischen Hauptplatine und Bedienfeld steckt nicht richtig.
Schalte das Gerät aus (geht es mit dem Knopf nicht aus: Netzteil und Batterien ziehen), stecke das Kabel gerade ein
und starte die Rettung noch einmal."""


def wait_main(seconds=90, screen=screen, sleep=time.sleep, now=time.time):
    """Wait until the firmware shows its main screen (number 1), True when it did. Stuck on screen 0 (no screen yet, the
    "00" frame) is what the red showed on the device with the panel cable C272 loose: the firmware waits for the panel."""
    end = now() + seconds
    while now() < end:
        if screen()[0] == 1: return True
        sleep(1)
    return False


def confirm(press=press):
    """The yes to "Are You Sure ?": the firmware reads SYSTEM.VSB from the card and writes it into the flash."""
    press("menu")


def picture(img):
    rows = ("".join("#" if (img[(y >> 3) * 128 + x] >> (y & 7)) & 1 else " " for x in range(128)).rstrip() for y in range(64))
    return "\n".join(r for r in rows if r.strip())


def show():
    cmd("halt"); img = rd(LCD, 1024); cmd("resume")
    print(picture(img))


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--model"]:
        model, args = args[1], args[2:]
    for k in args:
        if k == "install": install()
        elif k == "update":
            print("Warte auf den Hauptbildschirm der Firmware...")
            if not wait_main():
                show(); print(STUCK, file=sys.stderr); sys.exit(3)  # 3: debrick.sh skips the hand-key help
            install()
            print("Hauptbildschirm da. Ich drücke die Tasten:")
            err = to_question()
            if err: show(); raise SystemExit(err)
        elif k == "confirm": confirm()
        elif k != "show": print(k, press(k))
    show()

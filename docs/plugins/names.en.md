# All names

[Deutsche Version](names.md) | English version | [All pages](../plugins.en.md)

Every key, every LED and every knob has a name, so the code says what is meant:

```js
korg.onEvent("buttonPress", (key) => {
  if (key == korg.key.PART_LEFT) korg.led.PAD_1_RED = 255;
  if (key == korg.key.PART_RIGHT) korg.led.PAD_1_RED = korg.knobs.LEVEL;
});
```

The name is the label on the device in capitals, a space becomes an underscore: GATE ARP is `korg.key.GATE_ARP`. Exceptions are the
arrows (`PART_LEFT`, `PART_RIGHT`, `EDIT_LEFT`, `EDIT_RIGHT`) and the keys 1 to 4 (`BAR_1` to `BAR_4`). When a key has a second, blue
LED, it is called `korg.led.PLAY_BLUE` or `korg.led.BAR_1_BLUE`.

A name stands for its number and can be used in calculations. The editor reports a name that does not exist as an error and suggests
similar ones.

## Encoders and pads

Encoders and pads report with their `index`: a pad with 0 to 15 for pad 1 to 16, an encoder like this:

| Index | Encoder |
|---|---|
| 0 | VALUE / PATTERN, the big wheel |
| 1 | SAMPLE / OSC |
| 2 | CUTOFF |
| 3 | MOD. TYPE |
| 4 | IFX TYPE |

## List

<!-- names -->

**Keys**

| Name | Number | Device |
|---|---|---|
| `korg.key.REC` | 0 | REC |
| `korg.key.STOP` | 1 | STOP |
| `korg.key.PLAY` | 2 | PLAY |
| `korg.key.TAP` | 3 | TAP |
| `korg.key.GATE_ARP` | 4 | GATE ARP |
| `korg.key.TOUCH_SCALE` | 5 | TOUCH SCALE |
| `korg.key.MASTER_FX` | 6 | MASTER FX |
| `korg.key.MFX_HOLD` | 7 | MFX HOLD |
| `korg.key.EDIT_LEFT` | 8 | ◄ Edit |
| `korg.key.MENU` | 9 | MENU |
| `korg.key.SHIFT` | 10 | SHIFT |
| `korg.key.PART_LEFT` | 11 | ◄ Part |
| `korg.key.EDIT_RIGHT` | 12 | Edit ► |
| `korg.key.EXIT` | 13 | EXIT |
| `korg.key.WRITE` | 14 | WRITE |
| `korg.key.PART_RIGHT` | 15 | Part ► |
| `korg.key.PART_MUTE` | 16 | PART MUTE |
| `korg.key.PART_ERASE` | 17 | PART ERASE |
| `korg.key.LPF` | 18 | LPF |
| `korg.key.TRIGGER` | 19 | TRIGGER |
| `korg.key.HPF` | 20 | HPF |
| `korg.key.SEQUENCER` | 21 | SEQUENCER |
| `korg.key.BPF` | 22 | BPF |
| `korg.key.KEYBOARD` | 23 | KEYBOARD |
| `korg.key.CHORD` | 24 | CHORD |
| `korg.key.STEP_JUMP` | 25 | STEP JUMP |
| `korg.key.MFX_SEND` | 26 | MFX SEND |
| `korg.key.PATTERN_SET` | 27 | PATTERN SET |
| `korg.key.BAR_1` | 28 | Key 1 |
| `korg.key.BAR_2` | 29 | Key 2 |
| `korg.key.BAR_3` | 30 | Key 3 |
| `korg.key.BAR_4` | 31 | Key 4 |
| `korg.key.AMP_EG` | 32 | AMP EG |
| `korg.key.IFX_ON` | 33 | IFX ON |
| `korg.key.TOUCHPAD` | 34 | Touchpad touched |

**LEDs**

| Name | Number | Device |
|---|---|---|
| `korg.led.REC` | 18 | REC |
| `korg.led.STOP` | 19 | STOP |
| `korg.led.PLAY` | 9 | PLAY |
| `korg.led.PLAY_BLUE` | 21 | PLAY, blue LED |
| `korg.led.TAP` | 20 | TAP |
| `korg.led.GATE_ARP` | 26 | GATE ARP |
| `korg.led.TOUCH_SCALE` | 27 | TOUCH SCALE |
| `korg.led.MASTER_FX` | 28 | MASTER FX |
| `korg.led.MFX_HOLD` | 29 | MFX HOLD |
| `korg.led.EDIT_LEFT` | 5 | ◄ Edit |
| `korg.led.MENU` | 7 | MENU |
| `korg.led.SHIFT` | 10 | SHIFT |
| `korg.led.PART_LEFT` | 30 | ◄ Part |
| `korg.led.EDIT_RIGHT` | 6 | Edit ► |
| `korg.led.EXIT` | 8 | EXIT |
| `korg.led.WRITE` | 11 | WRITE |
| `korg.led.PART_RIGHT` | 31 | Part ► |
| `korg.led.PART_MUTE` | 32 | PART MUTE |
| `korg.led.PART_ERASE` | 33 | PART ERASE |
| `korg.led.LPF` | 12 | LPF |
| `korg.led.TRIGGER` | 34 | TRIGGER |
| `korg.led.HPF` | 13 | HPF |
| `korg.led.SEQUENCER` | 35 | SEQUENCER |
| `korg.led.BPF` | 14 | BPF |
| `korg.led.KEYBOARD` | 36 | KEYBOARD |
| `korg.led.CHORD` | 37 | CHORD |
| `korg.led.STEP_JUMP` | 38 | STEP JUMP |
| `korg.led.MFX_SEND` | 15 | MFX SEND |
| `korg.led.PATTERN_SET` | 39 | PATTERN SET |
| `korg.led.BAR_1` | 40 | Key 1 |
| `korg.led.BAR_1_BLUE` | 22 | Key 1, blue LED |
| `korg.led.BAR_2` | 41 | Key 2 |
| `korg.led.BAR_2_BLUE` | 23 | Key 2, blue LED |
| `korg.led.BAR_3` | 42 | Key 3 |
| `korg.led.BAR_3_BLUE` | 24 | Key 3, blue LED |
| `korg.led.BAR_4` | 43 | Key 4 |
| `korg.led.BAR_4_BLUE` | 25 | Key 4, blue LED |
| `korg.led.AMP_EG` | 16 | AMP EG |
| `korg.led.IFX_ON` | 17 | IFX ON |
| `korg.led.VALUE_PATTERN` | 0 | VALUE / PATTERN |
| `korg.led.SAMPLE_OSC` | 1 | SAMPLE / OSC |
| `korg.led.CUTOFF` | 2 | CUTOFF |
| `korg.led.MOD_TYPE` | 3 | MOD. TYPE |
| `korg.led.IFX_TYPE` | 4 | IFX TYPE |
| `korg.led.PAD_n_RED` | 44 + 2 (n - 1) | Pad n, red LED (n = 1 to 16) |
| `korg.led.PAD_n_BLUE` | 45 + 2 (n - 1) | Pad n, blue LED, shows the selected part (n = 1 to 16) |

**Knobs**

| Name | Number | Device |
|---|---|---|
| `korg.knobs.LEVEL` | 0 | LEVEL |
| `korg.knobs.PAN` | 1 | PAN |
| `korg.knobs.PITCH` | 2 | PITCH / GLIDE |
| `korg.knobs.RESONANCE` | 3 | RESONANCE |
| `korg.knobs.EG_INT` | 4 | EG INT. |
| `korg.knobs.MOD_DEPTH` | 5 | MOD. DEPTH |
| `korg.knobs.ATTACK` | 6 | ATTACK |
| `korg.knobs.IFX_EDIT` | 7 | IFX EDIT |
| `korg.knobs.DECAY` | 8 | DECAY / RELEASE |
| `korg.knobs.OSC_EDIT` | 9 | OSC EDIT |
| `korg.knobs.MOD_SPEED` | 10 | MOD. SPEED |

<!-- /names -->

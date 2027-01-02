# Device test: Sample Swap (More room for samples)

For community testers. German version with the full test list: [sample-swap.md](sample-swap.md).

Thanks for testing. Only test with a copy of your SD card saved on your computer. If something goes wrong: switch off,
hold EXIT and switch on again. The Electribe then runs without the new feature.

Please report: the colour of your Electribe, what you did, what happened. Photos of the display help.

The swap is always on, whatever the size of the sample file. At start the Electribe loads only the samples of the first
pattern, the rest when a pattern, a part or the OSC knob needs it. New and changed samples are saved to the
card on their own, EXPORT ALL SAMPLE is no longer needed. Holding EXIT at power-on starts without the swap.

## Red Electribe: many samples

1. In the app, under `Sample Manager -> Catalog`, choose "Read from the Electribe", add many of your own WAVs, more than 30 MB together, and choose "Write to the card".
2. Restart the Electribe. Does it start normally?
3. Build a few patterns that use different samples of your own.
4. Switch between the patterns, while stopped and while playing. Does every pattern sound right? Does the switch happen? While a switch waits for its samples, the lower line shows how many are loaded, e.g. `NEXT:002 1/3`. The same count (`1/3`) shows at the top left next to the tempo, and it goes when everything is loaded. It also shows after a switch while stopped, as long as the samples of the new pattern are still loading. It never shows in a menu.
5. Turn the OSC knob on a part. Do your samples show up, do they sound?
6. Import a sample with IMPORT SAMPLE and save it. Is it still there after a restart?
7. In SAMPLE EDIT, change CATEGORY or REVERSE on one of your own samples, press WRITE, then EXIT, restart. Is the change still there?
8. Change CATEGORY, pull the card, press WRITE and EXIT, then reinsert the card. Wait ten seconds and restart. Is the new category still there?
9. Choose EXPORT ALL SAMPLE in DATA UTILITY. Expect "Warning / Samples Auto-Saved" and no file change. After a restart, do the samples sound as before?
10. Restart while holding EXIT. The firmware loads the samples that fit into memory, and EXPORT ALL SAMPLE writes as in Korg's firmware. Restart without EXIT to restore the swap.
11. With only a few samples of your own (under 25 MB together): restart. Does it start faster than before? Turn the OSC knob: do all your samples show up, and does a chosen one sound after a short moment?
11a. In SAMPLE EDIT, turn the dial on the first page through the samples. Do all your samples show up, and does a chosen one sound on the pads after a short moment?
12. Just play the way you usually play. Anything that sounds wrong or hangs matters to us.

The internal auto-save lock has emulator checks: FF RAM does not mark a slot, WRITE saves a marked slot, and eviction or
confirmed deletion clears its mark. There is no device control for setting this internal mark.

## Blue Electribe: importing samples

The blue does not get the swap. Please only test importing:

1. In the app, under `Sample Manager -> Catalog`, choose "Read from the Electribe", add a few WAVs of your own and choose "Write to the card".
2. Restart the Electribe. DATA UTILITY > SAMPLE > SAMPLE EDIT: does SELECT SAMPLE list your samples?
3. On a part, turn the OSC knob past [Audio In] into the group [User]. Do your samples show up, do they sound?
4. Save the pattern, restart. Does the part play the same sample?

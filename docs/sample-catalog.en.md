# Catalogue

[Deutsche Version](sample-catalog.md) | English version

A catalogue is a collection of samples for your Electribe, with slots, names and values, and the patterns that go with them if you like.
On the Catalogue page in the Sample Manager you make as many as you want, for example one per live set. The catalogues are on this
device and are not uploaded anywhere.

## Make a catalogue

"New catalogue" takes:

| Source | What is in the catalogue |
|---|---|
| Sample file of the Electribe 2 (`.all`) | every sample with its name, values and slot |
| Pattern file with it (`.e2sallpat`, `.e2allpat`) | all patterns that belong to the samples |
| File of an ESX-1 or EMX-1 (`.esx`) | every sample with its name, pitch and loop |
| WAVs, a whole folder too | the sounds |
| Electribe, card or emulator | the samples that are there |
| Empty catalogue | nothing yet |

Several files at once make several catalogues. You can also drag files onto the page. Behind the three dots of a catalogue you rename it,
duplicate it, save it as a sample file, add a pattern file or delete it.

## Add and change samples

A click on a catalogue opens its samples. "Add" takes files, a folder or samples from your other catalogues. Those show only samples that
are missing here, each once. The app recognises a sample by its audio, under another name too.

In the app the sounds of the Sample Generator and the tracks of the Stem Extractor are there as well. A track that is too long for a sample
(about 2.5 minutes in stereo) has scissors instead of the checkbox: with them you cut a piece out of it in the editor.

You change name, slot, category, tune, +12 dB and one shot right in the list. The search finds names, slot, tempo and key, for example
"kick" or "125 bpm". Behind the three dots of a sample you replace it or save it as a WAV. For several samples at once set the
checkboxes, on a phone with a long press. "Save" takes the changes into the catalogue. The filter "Only new ones" shows what came in last.

"Order by category" gives the samples new slots, one category after the other. The patterns in the catalogue follow and still play their
samples. Without a pattern file in the catalogue the app asks first, since your patterns then play other samples.

The editor, the Stem Extractor and the Sample Generator save into a catalogue of your choice.

## Edit a sample

A click on the waveform opens the sample in a window, on a phone a tap on its name. This works with your own samples from slot 501 on. The
waveform stays at the top, with four tabs below it:

| Tab | What you do there |
|---|---|
| Cut | cut a stretch out, keep only the stretch, copy, paste, silence it, cut off silence at the start and the end, set the loop point |
| Tempo | check the tempo and enter a new one, from 60 to 300 BPM; the pitch stays the same or follows |
| Sound | louder, quieter, fade in and out, even out the loudness, reverse, EQ |
| Details | name, slot, category, tune and +12 dB |

For a stretch, drag across the waveform. Without a selection everything changes the whole sample. The magnet at the top right puts the
selection on the nearest beat. Behind the three dots you split the sample in the [Stem Extractor](ki-werkzeuge.en.md#stem-extractor), in the
app.

With "Loop point" the Electribe repeats the sample as long as the note sounds. Drag the flag in the waveform to where the repeat starts. It
runs from there to the end of the sample. Without a loop point one shot is on and the sample
plays once.

"Save" puts the sample back on the same slot. When the list already had open changes, you save them all together afterwards. When you
changed the sound and did not save it yet, the app asks before the window closes.

## Patterns with it

With a pattern file the catalogue shows for every sample how many patterns play it, and filters used and unused ones. The app asks before
a used sample loses its slot. When patterns play empty slots, their numbers are above the list. "Get the missing ones" fills them from a
sample file or another catalogue.

## Bring several loops to one tempo

Set the checkboxes of the loops and choose "Change tempo". Enter the new tempo and listen to it first. The pitch stays the same or follows
the tempo. This makes new samples with the tempo in their name, the old ones stay.

## Write to the Electribe

1. "Write to the device" shows what is there: the Electribe on the USB cable, its card in the computer, the emulator.
2. The catalogue replaces all samples of your own there. With "Keep what is there now as a catalogue first" checked, the old samples stay
   as a catalogue of their own.
3. Switch the Electribe off and on again, it only loads samples at startup.
4. When a pattern file belongs to it, that is now on the card in the folder `KORG/blechtribe/Patterns`. Load it on the device with IMPORT
   ALL PATTERN. This replaces all patterns on the device. The red opens the folder itself, on the blue you go there from the top of the
   card.

Patterns of a blue Electribe only fit a blue one, those of a red only a red one. A file that does not fit stays in the catalogue.

The blue Electribe loads 64 samples of your own at most. When the catalogue has more, the window says so before writing.

## Work on the Electribe itself

"Read from the Electribe" opens the samples of the connected Electribe in the same list. "Write to the card" transfers only your changes.

# Stem Extractor and Sample Generator

[Deutsche Version](ki-werkzeuge.md) | English version

Two pages of the app in the Sample Manager section. The Stem Extractor splits a song into its tracks. The Sample Generator turns a
description into a sound. Both run on a computer and on an Android phone and work on your device: songs, descriptions and results
do not leave it.

## Download a model

The app takes the model that fits your device best. When it is not there yet, the first "Extract" or "Generate" asks whether to
download it and goes straight on afterwards. From then on everything works offline. A download that was interrupted goes on where it
stopped. "Change model" lets you take another one or delete one. The Sample Generator on a phone has only one model, there "Delete model" stands
at the bottom of the page.

| Model | For | Download | Memory |
|---|---|---|---|
| 2 tracks | vocals and accompaniment | 70 MB | from 4 GB |
| 4 tracks | vocals, drums, bass, rest | 140 MB | from 4 GB |
| 5 tracks | like 4 tracks, plus piano | 174 MB | from 8 GB |
| Effects | single sounds, hits, noises | 1.6 GB, otherwise 2.3 GB, phone 1.1 GB | from 8 GB, phone from 4 GB |
| Music | melodies, chords, loops | 1.6 GB, otherwise 2.3 GB | from 8 GB |
| Large | sounds and music | 4.8 GB, otherwise 6.4 GB | from 16 GB |

For the Sample Generator the first size is for Macs with an Apple chip from macOS 15, the second for all other computers.
A phone has "Effects". With the first sound the Sample Generator adds working files: 1 GB on a phone, 1.7 GB on a computer of the second
size, 5.4 GB with "Large". The first model of each page
brings another 50 to 80 MB on a computer for Python and the programs that run it, and 3 to 14 MB on a phone.

| System | Stem Extractor | Sample Generator |
|---|---|---|
| Mac with Apple chip | from macOS 14 | from macOS 12 |
| Mac with Intel | from macOS 13 | no |
| Windows (64 bit) | yes | yes |
| Linux (64 bit, x86) | yes | yes |
| Android (64 bit) | yes | yes |

## Stem Extractor

Drop a song on the page or choose one, up to 10 minutes long, and press "Extract". The tracks then lie below each other with level, mute and waveform. "Save mix" saves
what you hear, the arrow next to a track saves that track. Both open the same [window as in the editor](sample-editor.en.md#save): onto the Electribe,
into the emulator, into a catalogue or as a WAV. The scissors open a track in the [editor](sample-editor.en.md),
where you cut it and put it on the Electribe.

Measured on a Mac with M5 and 32 GB, a song of 4 minutes:

| Model | Time | Memory |
|---|---|---|
| 2 tracks | 4.9 s | 1.0 GB |
| 4 tracks | 9.6 s | 1.6 GB |
| 5 tracks | 10.8 s | 1.9 GB |

## Sample Generator

Choose "One-shot" or "Loop". The app then asks page by page what it should be, in which style and how it sounds: tap, then "Next". Each
page ends with a field for words of your own, best in English. A loop also takes a tempo. The app sets the length to match, four bars for a loop. It turns what you picked into
the English description the model reads. "Write it yourself" shows you that description to change.

"Generate" makes four sounds, each one different. Silence at the start and the end is cut off, so a sound can be shorter than the length
you chose. The newest ones stand below on the last page, "Show all" opens the page "Generated samples" with all of them and a search. There you
listen to them or delete them. The scissors open a sound in the [editor](sample-editor.en.md), from there you put it on the Electribe. Behind
the three dots you put it into a [catalogue](sample-catalog.en.md), save it as a WAV, make four more with "More like this" or take over its
description.

The model "Effects" makes one-shots, the model "Music" makes loops, "Large" makes both. The phone only runs "Effects", so it has no
loops.

The words are in `src/sound-words.mjs`, their order follows the
[guide of Stability AI](https://github.com/Stability-AI/stable-audio-3/blob/main/docs/guides/prompting.md).

Measured on a Mac with M5 and 32 GB:

| Model | Length of the sound | Time | Memory |
|---|---|---|---|
| Effects | 5 s | 1.0 s | 1.8 GB |
| Music | 10 s | 1.3 s | 1.9 GB |
| Large | 30 s | 4.6 s | 4.7 GB |

## Where everything is

In the app's data folder under `ai`: the models in `files`, Python in `runtime`, songs and sounds in `results`. On the Mac that is
`~/Library/Application Support/`, on Windows `%LOCALAPPDATA%`, on Linux `~/.local/share/`, each in the app's folder.

## Licences

The Stem Extractor uses Spleeter by Deezer (MIT licence). The Sample Generator uses Stable Audio 3 by Stability AI: the Stability AI Community
License allows use free of charge up to a yearly revenue of 1 million US dollars. Whoever earns money with the sounds registers with
[Stability AI](https://stability.ai/community-license) first. The app shows the licence before the first download. All sources are in
[NOTICE](../NOTICE).

/** Hearing and drawing a sample entry of the Samples page: PCM out of the WAV, its peaks, and one voice that plays. */
import { wavChunks } from "../../src/sample-file.mjs";
import { closeOutput, openOutput } from "./playback.mjs";

const PEAKS = 120;

/** The channels of a 16 or 24-bit PCM WAV as floats, and its rate. */
export function pcmOf(wav) {
  const { fmt, data } = wavChunks(wav);
  const view = new DataView(wav.buffer, wav.byteOffset, wav.length);
  const channels = view.getUint16(fmt.at + 2, true);
  const width = view.getUint16(fmt.at + 14, true) / 8;
  const frames = Math.floor(data.size / (channels * width));
  const read = width === 3 ? at => ((view.getUint8(at) | (view.getUint16(at + 1, true) << 8)) << 8) / 0x80000000 : at => view.getInt16(at, true) / 0x8000;
  const out = Array.from({ length: channels }, () => new Float32Array(frames));
  for (let i = 0, at = data.at; i < frames; i++) for (let c = 0; c < channels; c++, at += width) out[c][i] = read(at);
  return { channels: out, frames, rate: view.getUint32(fmt.at + 4, true) };
}

/** Loudest value per column, for window.ui.drawWave. */
export function peaksOf(wav) {
  const { channels, frames } = pcmOf(wav);
  return window.ui.peaksFromBuffer({ numberOfChannels: channels.length, length: frames, getChannelData: c => channels[c] }, PEAKS);
}

/** One voice: a new sample stops the one before, and any other player of the app. */
export function samplePlayer() {
  let playing = null;
  const stop = () => {
    if (!playing) return;
    const { node, frame, onEnd } = playing;
    playing = null;
    cancelAnimationFrame(frame);
    node.onended = null;
    node.stop();
    window.ui?.releaseAudio(stop);
    closeOutput();
    onEnd();
  };
  return {
    stop,
    /** Called in the click itself: a browser lets sound start only from there, and loading over USB takes longer. */
    unlock: openOutput,
    /** Plays `wav` at the pitch of `tune` semitones; `onProgress` gets 0 to 1. */
    play(wav, { tune = 0, onProgress, onEnd }) {
      stop();
      const context = openOutput();
      const { channels, frames, rate } = pcmOf(wav);
      const buffer = context.createBuffer(channels.length, frames, rate);
      channels.forEach((data, c) => buffer.copyToChannel(data, c));
      const node = new AudioBufferSourceNode(context, { buffer, playbackRate: 2 ** (tune / 12) });
      node.connect(context.destination);
      window.ui?.claimAudio(stop);
      const begun = context.currentTime;
      const length = frames / rate / 2 ** (tune / 12);
      const tick = () => {
        onProgress(Math.min(1, (context.currentTime - begun) / length));
        playing.frame = requestAnimationFrame(tick);
      };
      node.onended = stop;
      playing = { node, onEnd, frame: requestAnimationFrame(tick) };
      node.start();
    },
  };
}

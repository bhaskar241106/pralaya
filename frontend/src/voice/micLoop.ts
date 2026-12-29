/**
 * Always-on microphone. Finds where speech starts and ends by loudness and hands over each
 * utterance as a 16 kHz WAV, so nobody has to press a button to talk.
 */

import { ClapDetector } from "./clapDetector";

const TARGET_RATE = 16000;
const FRAME_SIZE = 2048;
const START_FRAMES = 3;
const PRE_ROLL_FRAMES = 8;
const END_SILENCE_MS = 1100;
const MIN_SPEECH_MS = 300;
const MAX_UTTERANCE_MS = 15000;
const MIN_THRESHOLD = 0.012;

export interface MicLoopHandlers {
  onSpeechStart: () => void;
  onUtterance: (wavBase64: string, durationMs: number) => void;
  onDiscarded: () => void;
  /** Two claps or two finger snaps. Heard even while the app is speaking. */
  onDoubleClap: () => void;
  /** The microphone was unplugged or taken away. */
  onLost: () => void;
}

export class MicLoop {
  private stream: MediaStream | null = null;
  private rawStream: MediaStream | null = null;
  private context: AudioContext | null = null;
  /** Held so the browser does not discard it while it is listening. */
  private clapNode: ScriptProcessorNode | null = null;
  private muted = false;
  private disposed = false;

  private noiseFloor = 0.004;
  private preRoll: Float32Array[] = [];
  private frames: Float32Array[] = [];
  private loudRun = 0;
  private loudFrames = 0;
  private quietFrames = 0;
  private quietest = Infinity;
  private speaking = false;

  constructor(private readonly handlers: MicLoopHandlers) {}

  /** Resolves once audio is flowing; rejects if the microphone is refused or missing. */
  async start(): Promise<void> {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error("This browser cannot use the microphone on this address.");
    }
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    if (this.disposed) {
      stream.getTracks().forEach((t) => t.stop());
      return;
    }
    this.stream = stream;
    stream.getAudioTracks()[0]?.addEventListener("ended", () => {
      if (!this.disposed) this.handlers.onLost();
    });
    const context = new AudioContext();
    this.context = context;
    const source = context.createMediaStreamSource(stream);
    // ScriptProcessor is deprecated but, unlike AudioWorklet, works in every Android WebView.
    const processor = context.createScriptProcessor(FRAME_SIZE, 1, 1);
    processor.onaudioprocess = (ev) => this.onFrame(ev.inputBuffer.getChannelData(0));
    source.connect(processor);
    processor.connect(context.destination);
    await this.listenForClaps(context, stream);
  }

  /** Noise reduction removes claps, so they need a second, untouched feed of the microphone. */
  private async listenForClaps(context: AudioContext, fallback: MediaStream) {
    try {
      this.rawStream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
      });
    } catch {
      this.rawStream = null;
    }
    if (this.disposed) {
      this.rawStream?.getTracks().forEach((t) => t.stop());
      return;
    }
    const detector = new ClapDetector(context.sampleRate, () => {
      if (!this.disposed) this.handlers.onDoubleClap();
    });
    const source = context.createMediaStreamSource(this.rawStream ?? fallback);
    const processor = context.createScriptProcessor(1024, 1, 1);
    processor.onaudioprocess = (ev) => detector.process(ev.inputBuffer.getChannelData(0));
    source.connect(processor);
    processor.connect(context.destination);
    this.clapNode = processor;
  }

  /** Browsers may hold audio until the page is touched once; false means it is still held. */
  async resume(): Promise<boolean> {
    if (!this.context) return false;
    if (this.context.state === "suspended") {
      // resume() stays pending while the browser is waiting for a gesture.
      await Promise.race([
        this.context.resume().catch(() => {}),
        new Promise((resolve) => setTimeout(resolve, 400)),
      ]);
    }
    return this.context.state === "running";
  }

  setMuted(muted: boolean) {
    if (this.muted === muted) return; // Keep what is being said right now
    this.muted = muted;
    this.reset();
  }

  dispose() {
    this.disposed = true;
    this.stream?.getTracks().forEach((t) => t.stop());
    this.rawStream?.getTracks().forEach((t) => t.stop());
    this.clapNode?.disconnect();
    void this.context?.close().catch(() => {});
    this.stream = null;
    this.context = null;
  }

  private reset() {
    this.preRoll = [];
    this.frames = [];
    this.loudRun = 0;
    this.loudFrames = 0;
    this.quietFrames = 0;
    this.quietest = Infinity;
    this.speaking = false;
  }

  private onFrame(input: Float32Array) {
    if (this.muted || this.disposed || !this.context) return;
    const frameMs = (FRAME_SIZE / this.context.sampleRate) * 1000;
    const frame = new Float32Array(input);
    let sum = 0;
    for (const v of frame) sum += v * v;
    const level = Math.sqrt(sum / frame.length);
    const loud = level > Math.max(MIN_THRESHOLD, this.noiseFloor * 3);

    if (!this.speaking) {
      if (!loud) this.noiseFloor = this.noiseFloor * 0.95 + level * 0.05;
      this.loudRun = loud ? this.loudRun + 1 : 0;
      this.preRoll.push(frame);
      if (this.preRoll.length > PRE_ROLL_FRAMES) this.preRoll.shift();
      if (this.loudRun >= START_FRAMES) {
        this.speaking = true;
        this.frames = this.preRoll;
        this.preRoll = [];
        this.loudFrames = this.loudRun;
        this.handlers.onSpeechStart();
      }
      return;
    }

    this.frames.push(frame);
    this.quietest = Math.min(this.quietest, level);
    if (loud) {
      this.loudFrames += 1;
      this.quietFrames = 0;
    } else {
      this.quietFrames += 1;
    }

    const tooLong = this.frames.length * frameMs >= MAX_UTTERANCE_MS;
    if (this.quietFrames * frameMs < END_SILENCE_MS && !tooLong) return;

    // Never went quiet: that is background noise such as rain or an engine, so adapt to it.
    if (tooLong) this.noiseFloor = Math.max(this.noiseFloor, this.quietest);
    const captured = this.frames;
    const longEnough = this.loudFrames * frameMs >= MIN_SPEECH_MS;
    this.reset();
    if (longEnough) {
      this.handlers.onUtterance(
        encodeWav(captured, this.context.sampleRate),
        captured.length * frameMs
      );
    } else {
      this.handlers.onDiscarded();
    }
  }
}

function encodeWav(frames: Float32Array[], sourceRate: number): string {
  const total = frames.reduce((n, f) => n + f.length, 0);
  const input = new Float32Array(total);
  let offset = 0;
  for (const f of frames) {
    input.set(f, offset);
    offset += f.length;
  }

  const ratio = sourceRate / TARGET_RATE;
  const length = Math.floor(total / ratio);
  const view = new DataView(new ArrayBuffer(44 + length * 2));
  const ascii = (at: number, text: string) => {
    for (let i = 0; i < text.length; i += 1) view.setUint8(at + i, text.charCodeAt(i));
  };
  ascii(0, "RIFF");
  view.setUint32(4, 36 + length * 2, true);
  ascii(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, TARGET_RATE, true);
  view.setUint32(28, TARGET_RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  ascii(36, "data");
  view.setUint32(40, length * 2, true);
  for (let i = 0; i < length; i += 1) {
    // Averaging the source samples behind each output sample avoids harsh aliasing.
    const from = Math.floor(i * ratio);
    const to = Math.max(from + 1, Math.min(total, Math.floor((i + 1) * ratio)));
    let acc = 0;
    for (let j = from; j < to; j += 1) acc += input[j];
    const sample = Math.max(-1, Math.min(1, acc / (to - from)));
    view.setInt16(44 + i * 2, sample * 32767, true);
  }

  const bytes = new Uint8Array(view.buffer);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return btoa(binary);
}

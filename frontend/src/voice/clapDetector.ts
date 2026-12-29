/**
 * Hears two claps or two finger snaps. Both are a sudden, sharp sound that dies away at once;
 * speech, music and engines start more slowly or carry on, so they are ignored.
 */

const BLOCK_MS = 5;
const MIN_LEVEL = 0.008;
const OVER_BACKGROUND = 8;
const DECAY_MS = 90;
const MIN_GAP_MS = 120;
const MAX_GAP_MS = 800;
const QUIET_BEFORE_MS = 250;

export class ClapDetector {
  private readonly blockSize: number;
  private filled = 0;
  private sharpSum = 0;
  private fullSum = 0;
  private lastSample = 0;
  private now = 0;

  private sharpFloor = 0.002;
  private fullFloor = 0.004;
  private recent: number[] = [];
  private lastBusyAt = -Infinity;
  private candidate: { at: number; sharp: number; full: number; quietBefore: boolean } | null = null;
  private firstClapAt = -Infinity;

  constructor(
    sampleRate: number,
    private readonly onDoubleClap: () => void
  ) {
    this.blockSize = Math.round((sampleRate * BLOCK_MS) / 1000);
  }

  process(samples: Float32Array) {
    for (const sample of samples) {
      const sharp = sample - this.lastSample; // keeps the crack, drops the voice
      this.lastSample = sample;
      this.sharpSum += sharp * sharp;
      this.fullSum += sample * sample;
      this.filled += 1;
      if (this.filled === this.blockSize) {
        this.onBlock(
          Math.sqrt(this.sharpSum / this.blockSize),
          Math.sqrt(this.fullSum / this.blockSize)
        );
        this.filled = 0;
        this.sharpSum = 0;
        this.fullSum = 0;
      }
    }
  }

  private onBlock(sharp: number, full: number) {
    this.now += BLOCK_MS;
    const before = this.recent.length ? this.recent.reduce((a, b) => a + b, 0) / this.recent.length : 0;
    this.recent.push(sharp);
    if (this.recent.length > 4) this.recent.shift();

    if (this.candidate) {
      const c = this.candidate;
      const age = this.now - c.at;
      if (age <= 15) {
        c.sharp = Math.max(c.sharp, sharp);
        c.full = Math.max(c.full, full);
      }
      if (age < DECAY_MS) return;
      this.candidate = null;
      if (sharp < c.sharp * 0.2 && full < c.full * 0.3) {
        this.onClap(c.at, c.quietBefore);
      } else {
        this.firstClapAt = -Infinity;
        this.lastBusyAt = this.now;
      }
      return;
    }

    if (sharp > Math.max(MIN_LEVEL, this.sharpFloor * OVER_BACKGROUND) && before < sharp * 0.3) {
      const quietBefore = this.now - this.lastBusyAt > QUIET_BEFORE_MS;
      this.candidate = { at: this.now, sharp, full, quietBefore };
      return;
    }
    if (full > Math.max(0.02, this.fullFloor * 4)) this.lastBusyAt = this.now;
    this.sharpFloor = this.sharpFloor * 0.99 + sharp * 0.01;
    this.fullFloor = this.fullFloor * 0.99 + full * 0.01;
  }

  private onClap(at: number, quietBefore: boolean) {
    const gap = at - this.firstClapAt;
    if (gap >= MIN_GAP_MS && gap <= MAX_GAP_MS) {
      this.firstClapAt = -Infinity;
      this.onDoubleClap();
    } else if (quietBefore) {
      this.firstClapAt = at;
    }
  }
}

/** Two rising notes: "I heard you". */
export function playChime() {
  try {
    const audio = new AudioContext();
    [660, 990].forEach((frequency, i) => {
      const at = audio.currentTime + i * 0.11;
      const tone = audio.createOscillator();
      const volume = audio.createGain();
      tone.frequency.value = frequency;
      volume.gain.setValueAtTime(0.0001, at);
      volume.gain.exponentialRampToValueAtTime(0.18, at + 0.02);
      volume.gain.exponentialRampToValueAtTime(0.0001, at + 0.28);
      tone.connect(volume).connect(audio.destination);
      tone.start(at);
      tone.stop(at + 0.3);
    });
    setTimeout(() => void audio.close(), 700);
  } catch {
    // The screen and the spoken reply still show that it woke up.
  }
}

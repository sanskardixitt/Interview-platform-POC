/**
 * Browser-side audio: record the mic and convert anything to 16 kHz mono 16-bit WAV,
 * so every STT vendor receives byte-identical input.
 *
 * We capture at the device's native rate and resample at the end with an
 * OfflineAudioContext. (Creating a 16 kHz AudioContext directly breaks in Firefox.)
 */

const TARGET_RATE = 16000

const WORKLET = `
class Capture extends AudioWorkletProcessor {
  process(inputs) {
    const ch = inputs[0] && inputs[0][0]
    if (ch) this.port.postMessage(ch.slice(0))
    return true
  }
}
registerProcessor("capture", Capture)
`

export type Recorder = {
  stop: () => Promise<Blob>
  cancel: () => void
}

export async function startRecording(onLevel: (rms: number) => void): Promise<Recorder> {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  })
  const ctx = new AudioContext()
  const moduleUrl = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }))
  await ctx.audioWorklet.addModule(moduleUrl)
  URL.revokeObjectURL(moduleUrl)

  const source = ctx.createMediaStreamSource(stream)
  const node = new AudioWorkletNode(ctx, "capture")
  const chunks: Float32Array[] = []
  node.port.onmessage = (e: MessageEvent<Float32Array>) => {
    chunks.push(e.data)
    let sum = 0
    for (const v of e.data) sum += v * v
    onLevel(Math.sqrt(sum / e.data.length))
  }
  source.connect(node)

  const cleanup = () => {
    node.port.onmessage = null
    source.disconnect()
    node.disconnect()
    stream.getTracks().forEach((t) => t.stop())
    void ctx.close()
  }

  return {
    cancel: cleanup,
    stop: async () => {
      const rate = ctx.sampleRate
      cleanup()
      const total = chunks.reduce((n, c) => n + c.length, 0)
      const pcm = new Float32Array(total)
      let off = 0
      for (const c of chunks) {
        pcm.set(c, off)
        off += c.length
      }
      return encodeWav(await resample(pcm, rate))
    },
  }
}

/** Decode any browser-supported audio file (mp3, m4a, wav, webm...) to a 16 kHz mono WAV. */
export async function fileToWav(file: File): Promise<Blob> {
  const ctx = new AudioContext()
  try {
    const buf = await ctx.decodeAudioData(await file.arrayBuffer())
    const mono = new Float32Array(buf.length)
    for (let ch = 0; ch < buf.numberOfChannels; ch++) {
      const data = buf.getChannelData(ch)
      for (let i = 0; i < data.length; i++) mono[i] += data[i] / buf.numberOfChannels
    }
    return encodeWav(await resample(mono, buf.sampleRate))
  } finally {
    void ctx.close()
  }
}

async function resample(pcm: Float32Array, fromRate: number): Promise<Float32Array> {
  if (fromRate === TARGET_RATE || pcm.length === 0) return pcm
  const length = Math.max(1, Math.ceil((pcm.length * TARGET_RATE) / fromRate))
  const off = new OfflineAudioContext(1, length, TARGET_RATE)
  const src = off.createBuffer(1, pcm.length, fromRate)
  src.copyToChannel(new Float32Array(pcm), 0)
  const node = off.createBufferSource()
  node.buffer = src
  node.connect(off.destination)
  node.start()
  return (await off.startRendering()).getChannelData(0)
}

function encodeWav(samples: Float32Array): Blob {
  const buffer = new ArrayBuffer(44 + samples.length * 2)
  const v = new DataView(buffer)
  const str = (o: number, s: string) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)))
  str(0, "RIFF")
  v.setUint32(4, 36 + samples.length * 2, true)
  str(8, "WAVE")
  str(12, "fmt ")
  v.setUint32(16, 16, true)
  v.setUint16(20, 1, true) // PCM
  v.setUint16(22, 1, true) // mono
  v.setUint32(24, TARGET_RATE, true)
  v.setUint32(28, TARGET_RATE * 2, true)
  v.setUint16(32, 2, true)
  v.setUint16(34, 16, true)
  str(36, "data")
  v.setUint32(40, samples.length * 2, true)
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]))
    v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true)
  }
  return new Blob([buffer], { type: "audio/wav" })
}

export const wavDuration = (blob: Blob) => (blob.size - 44) / (TARGET_RATE * 2)

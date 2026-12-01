# STT + TTS Cost Comparison: 500 interviews / month 🎙️

> **Is file ka goal:** Third-party APIs vs Cloud (AWS / Azure / Google) vs Open source (self-host), teeno ko **realistic monthly cost** pe compare karna. Workload: 500 interviews/month, har interview 30 min, Indian English + Hinglish.
>
> **Prices checked:** 2026-11-12, official pricing pages se (list price, GST se pehle, enterprise discount ke bina).
> **Live formulas wali sheet:** [voice-stack-cost-500-interviews.xlsx](voice-stack-cost-500-interviews.xlsx). `Inputs` tab pe volume, minutes, INR rate badlo, sab update ho jaayega.

---

## TL;DR ⚡

| Stack | Category | Vendor bill / month | Per interview | Owning cost / month* | Verdict |
|---|---|---|---|---|---|
| **A. Deepgram + AssemblyAI + ElevenLabs Flash** | Third-party | **$388** | $0.78 (₹74) | $563 | ✅ **RECOMMENDED** (agar audio India ke bahar ja sakta hai) |
| **B. Soniox + Soniox + Sarvam Bulbul** | Third-party | **$139** | $0.28 (₹26) | $356 | 🧪 POC challenger (sabse sasta) |
| **C. Sarvam end-to-end** | Third-party (Indian) | **$255** + GST | $0.51 (₹48) | $580 | 🇮🇳 **India residency chahiye to ye** |
| **D. AWS Transcribe + Polly (Mumbai)** | Cloud | **$304** | $0.61 (₹58) | $512 | ☁️ Best cloud option |
| E. Azure Speech (Central India) | Cloud | $355 | $0.71 (₹67) | $563 | Alternative |
| F. Google Chirp 3 | Cloud | $375 | $0.75 (₹71) | $583 | ❌ Mehnga + STT India region nahi |
| G. Self-host Nemotron + Maya 2 (AWS L4) | Open source | $510 | $1.02 (₹97) | **$2,177** | ❌ 500 pe nahi |
| H. Same, E2E Networks GPUs | Open source | $272 + GST | $0.55 (₹52) | **$1,939** | ❌ 500 pe nahi |

\* **Owning cost** = vendor bill + engineer ka time (upkeep + one-time setup ÷ 12, $25/hr pe).

**3 baatein jo yaad rakhni hai:**
1. **500 interviews pe vendor bill chhota hai: $140–390/month.** Per interview ₹26–74. Isse zyada engineer ka time kharch hota hai. Isliye **sabse kam moving parts wala stack** chuno, sabse sasta nahi.
2. **Open source 500 pe kabhi nahi jeetega.** GPU bill theek-thaak hai ($270–510), lekin streaming server + Hinglish eval + on-call ka engineering ~$1,700/month ka hai. Break-even **~5,000 interviews/month** ke aas-paas aata hai, aur wo bhi tab jab L4 pe 20 streams chalein (UNVERIFIED).
3. **Decision cost nahi, Hinglish accuracy aur data residency decide karegi.** Stacks ke beech difference sirf $100–250/month hai. Isliye POC mein golden audio set pe test karo (Section 7).

---

## 1. Assumptions (workload math) 🧮

| Input | Value | Kyun |
|---|---|---|
| Interviews / month | 500 | Target |
| Live STT minutes / interview | 30 | Stream poore interview khula rehta hai. Zyada-tar vendors **bheje gaye audio** pe bill karte hain, sirf speech pe nahi. Conservative choice. |
| Post-call STT minutes / interview | 30 | Recording dobara transcribe hoti hai evaluation ke liye (better accuracy + diarization). Nahi chahiye to sheet mein 0 karo. |
| AI bolta hai / interview | 10 min × 800 chars/min = **8,000 chars** | Interview mein candidate zyada bolta hai |
| Peak simultaneous interviews | 5 | Business hours IST, ~23 interviews/working day |
| INR / USD | ₹95 | Estimate, sheet mein badal lo |

**Monthly volume:** 15,000 min live STT · 15,000 min post-call STT · **4.0M TTS characters**.

---

## 2. Live STT: teeno categories 🎧

Sorted by category, phir cost. "Per interview" = 30 min stream.

| Option | Category | Price | Monthly @500 | Per interview | Hinglish / en-IN | India data | Verdict |
|---|---|---|---|---|---|---|---|
| **Soniox stt-rt-v6** | Third-party | ~$0.12/hr | **$30** | $0.06 | Hindi ✅, mid-sentence switching (claimed) | On request | 💰 Budget pick |
| Speechmatics Linden 1 | Third-party | $0.30/hr (intro) | $75 | $0.15 | Hindi ✅, bilingual pack ❌ | ? | Alternative |
| ElevenLabs Scribe v3 Live + keyterms | Third-party | $0.30/hr | $75 | $0.15 | Hindi high-accuracy tier, live code-switch | Enterprise | Challenger |
| **Sarvam Saaras v4** | Third-party 🇮🇳 | ₹0.49/min | **$77** + GST | $0.15 | **`codemix` mode, best Hindi WER** (3.8%) | ✅ Default | 🇮🇳 India pick |
| Deepgram Nova-3 Multi via **LiveKit Inference** | Third-party | $0.0058/min | $87 | $0.17 | Same as Deepgram | Scale plan pe | Deepgram ka sasta raasta |
| AssemblyAI Universal-3.6 Pro RT | Third-party | $0.45/hr | $113 | $0.23 | **Documented Hindi-English code-switch** | ❌ US/EU | Challenger (Hinglish) |
| **Deepgram Nova-3 Multi + keyterms** | Third-party | $0.0105/min | **$158** | $0.32 | en-IN + hi ✅, code-switch docs mein confirm nahi | ✅ India endpoint | ✅ Recommended |
| Gladia Solaria-1 | Third-party | €0.68/hr | $196 | $0.39 | Hindi + code-switch | ? | ❌ Default training opt-in |
| OpenAI gpt-live-transcribe | Third-party | $0.017/min | $255 | $0.51 | Unverified | ❌ | ❌ Sabse mehnga |
| **AWS Transcribe streaming** | Cloud | $0.010/min | **$150** | $0.30 | en-IN / hi-IN, code-switch ❌ (ek language per stream) | ✅ Mumbai | ☁️ Cloud pick |
| Google STT v2 Chirp 3 | Cloud | $0.016/min | $240 | $0.48 | en-IN / hi-IN | ❌ sirf us/eu | ❌ |
| Azure Speech real-time | Cloud | $1.00/hr (+$0.30 lang-ID) | $250 | $0.50 | en-IN / hi-IN, Hinglish ke liye lang-ID add-on | ✅ Central India | Alternative |
| NVIDIA Nemotron 3.5 ASR Streaming | Open source | 2× L4 AWS Mumbai | $510 (fixed) | $1.02 | Hindi WER 8.1%, en-IN locale ❌ | ✅ Apne servers | ❌ 500 pe nahi |
| Same on E2E Networks L4 | Open source | ₹49/hr/GPU | $272 + GST | $0.55 | Same | ✅ | ❌ 500 pe nahi |
| Whisper large-v3-turbo | Open source | Same GPUs | $510 | $1.02 | Base Hinglish WER ~30% 😬 | ✅ | ❌ |

**Gotchas jo bill badha sakte hain:**
- **AssemblyAI** streaming session ka **idle time bhi bill** karta hai. Aur sasta $0.15/hr model **Hindi support nahi karta**, sirf U-3.6 Pro karta hai.
- **Deepgram** streaming add-ons alag lagte hain: keyterms $0.0013/min, diarization $0.0020/min.
- **LiveKit Inference** Deepgram ko $0.0058/min pe bechta hai, jo Deepgram PAYG se 37% sasta hai. Hum LiveKit already use kar rahe hain, to ye free win hai. Bas keyterm support verify karo.
- **Soniox v6** 9 din purana hai (2026-11-03). v5 2026-12-15 ko band ho jaayega.

---

## 3. Post-call STT (evaluation ke liye re-transcribe) 📝

| Option | Category | Price | Monthly @500 | India data | Verdict |
|---|---|---|---|---|---|
| Soniox async v6 | Third-party | $0.10/hr, diarization incl. | **$25** | On request | 💰 Budget |
| Azure batch | Cloud | $0.18/hr | $45 | ✅ | Cloud alternative |
| Google Chirp 3 dynamic batch | Cloud | $0.003/min (24 h ke andar result) | $45 | ❌ | Sasta, lekin India region nahi |
| ElevenLabs Scribe v3 + keyterms | Third-party | ~$0.25/hr | $63 | Enterprise | Alternative |
| **AssemblyAI U-3.5 Pro + diarization + keyterms** | Third-party | $0.28/hr | **$70** | ❌ | ✅ Recommended |
| AWS Transcribe batch | Cloud | $0.006/min | $90 | ✅ Mumbai | Cloud pick |
| Sarvam Saaras + diarization | Third-party 🇮🇳 | ₹0.59/min | $93 + GST | ✅ | India pick |
| Deepgram Nova-3 Multi pre-recorded + keyterms | Third-party | $0.0065/min, diarization incl. | $98 | ✅ India endpoint | India + Deepgram |
| Self-host Nemotron (same GPU pool) | Open source | idle GPU time | $0 extra | ✅ | Sirf self-host stack ke saath |

---

## 4. TTS (AI interviewer ki awaaz) 🔊

4.0M chars/month. Plan-based vendors ke liye sabse sasta **valid** plan liya hai (concurrency bhi dekha hai).

| Option | Category | Price | Monthly @500 | Per interview | Hindi / en-IN | Verdict |
|---|---|---|---|---|---|---|
| Murf Falcon 2.1 | Third-party | $10 / 1M | **$40** | $0.08 | en-IN + Hindi code-mix | ⚠️ Sabse sasta, lekin **India mein sirf 2 concurrent** (peak 5 chahiye) |
| Google Neural2 | Cloud | $16 / 1M (1M free) | $48 | $0.10 | en-IN / hi-IN, purani awaaz | Budget cloud |
| Azure Neural | Cloud | $15 / 1M | $60 | $0.12 | en-IN + hi-IN voices, <300 ms | Cloud alternative |
| **AWS Polly Neural** | Cloud | $16 / 1M | **$64** | $0.13 | **Kajal = bilingual en-IN/hi-IN** (Hinglish ke liye achha) | ☁️ Cloud pick |
| Smallest.ai Lightning v3.1 | Third-party 🇮🇳 | $17.50 / 1M | $70 | $0.14 | Indian Hindi voices, code-mixing | Challenger |
| Inworld TTS-2 | Third-party | $20 / 1M (Creator) | $80 | $0.16 | Hindi **UNVERIFIED** | Pehle Hindi test karo |
| **Sarvam Bulbul v4 Flash** | Third-party 🇮🇳 | ₹2,000 / 1M | **$84** + GST | $0.17 | en-IN + hi-IN, `enhi` code-mix tag | 💰🇮🇳 Budget + India pick |
| Azure Neural HD | Cloud | $22 / 1M | $88 | $0.18 | Multilingual HD voices | Alternative |
| Google Chirp 3 HD | Cloud | $30 / 1M (1M free) | $90 | $0.18 | en-IN + hi-IN + 8 Indian langs | Alternative |
| AWS Polly Generative | Cloud | $30 / 1M | $120 | $0.24 | Kajal / Arjun / Kiara | Zyada natural |
| **ElevenLabs Flash v2.5 / v4 Turbo** | Third-party | $0.04 / 1K (Pro $99 min) | **$160** | $0.32 | Hindi ✅, Indian voices library mein, ~75–100 ms | ✅ Recommended (quality) |
| Cartesia Sonic 3.6 | Third-party | Startup $49 + $45/1M | $173 | $0.35 | Hindi (Latin script bhi), en-IN preset nahi | Challenger: **concurrency 5 = exactly peak** |
| Rime Coda v2 | Third-party | $0.04/min (per minute billing) | $200 | $0.40 | Hindi sirf Coda pe | Alternative |
| Maya 2 Native (Apache-2.0) | Open source | same L4 pool | $510 | $1.02 | Hindi + English, code-mix CER 3.5% | ❌ 500 pe nahi |
| ~~Deepgram Aura-2~~ | Third-party | $30 / 1M | $120 | — | **Hindi ❌, en-IN ❌** | Excluded |
| ~~OpenAI tts-1 / gpt-4o-mini-tts~~ | Third-party | $15 / 1M | $60 | — | — | **2027-01-06 ko band** |
| ~~Gemini 3.8 Flash TTS~~ | Cloud | ~$15 / 1M | $60 | — | — | Preview, **2027 mein price 2×** |

**Blueprint mein Cartesia tha, yahan ElevenLabs Flash kyun?**
- 500 pe cost almost same hai ($160 vs $173).
- Cartesia Startup plan ki concurrency **5** hai, yani peak pe zero headroom. Aur overage **default OFF** hai, to limit hit hote hi audio interview ke beech ruk jaata hai.
- ElevenLabs Pro: 20 concurrent, Indian voices ready.
- Cartesia ko POC mein challenger rakho. Agar latency mein jeete to Scale ($299) le lo.

**Sarvam tip:** Bulbul ko **Devanagari** mein text bhejo. Docs khud kehte hain romanised Hinglish se quality "significantly" girti hai. Matlab LLM output ko TTS se pehle transliterate karna padega.

---

## 5. Complete stacks: owning cost 🏗️

| Stack | Live STT | Post-call | TTS | Bill | Engineer | **Owning** | @5,000 / interview |
|---|---|---|---|---|---|---|---|
| A. Quality | Deepgram Nova-3 Multi | AssemblyAI U-3.5 Pro | ElevenLabs Flash | $388 | $175 | **$563** | $0.81 |
| B. Budget | Soniox rt-v6 | Soniox async | Sarvam Bulbul v4 Flash | $139 | $217 | **$356** | $0.31 |
| C. India (Sarvam) | Saaras v4 | Saaras + diarization | Bulbul v4 Flash | $255 | $325 | **$580** | $0.56 |
| D. AWS | Transcribe streaming | Transcribe batch | Polly Neural | $304 | $208 | **$512** | $0.65 |
| E. Azure | Speech real-time | Batch | Neural | $355 | $208 | **$563** | $0.75 |
| F. Google | Chirp 3 | Dynamic batch | Chirp 3 HD | $375 | $208 | **$583** | $0.85 |
| G. Self-host AWS | Nemotron 3.5 | Nemotron (same GPU) | Maya 2 Native | $510 | $1,667 | **$2,177** | $0.54 |
| H. Self-host E2E | Nemotron 3.5 | Nemotron (same GPU) | Maya 2 Native | $272 | $1,667 | **$1,939** | $0.44 |

**Notice karo:**
- **A, D, E, F ka owning cost ~$510–585** mein hai, yani almost barabar. Isliye cloud vs third-party ka decision **quality + data residency** pe hoga, price pe nahi.
- **B sabse sasta hai** kyunki Soniox bahut sasta hai. Lekin Soniox v6 naya hai aur Hinglish pe proof nahi hai, isliye pehle POC.
- **5,000 interviews pe picture palat jaati hai:** self-host (G/H) $0.44–0.54 per interview pe aa jaata hai, jo A ($0.81) se sasta hai. B phir bhi sabse sasta ($0.31) hai. Yahi woh point hai jahan self-host ko dobara socho.

---

## 6. Open source: 500 pe kyun nahi? 🔧

**GPU math:**
- Peak 5 streams. Ek L4 (24 GB) pe Nemotron STT (~2 GB) + Maya 2 TTS (~12 GB) dono fit ho jaate hain. Capacity ka <10% use hoga.
- Lekin **minimum 2 GPU** chahiye (ek crash hua to saare interviews down).
- 2 × L4 × 264 hrs (business hours schedule) = **$510/month AWS Mumbai**, ya **₹25,872 (~$272) E2E Networks**.
- 24/7 chalao to AWS pe $1,411/month.

**Engineering (asli kharcha):**
- Setup ~25 engineer-days: streaming WebSocket server, VAD/endpointing, Hinglish fine-tune ya eval, Devanagari/Latin normalisation, load test, monitoring.
- Upkeep ~50 hrs/month: model upgrades, GPU alerts, on-call.
- $25/hr pe = **~$1,667/month**. Ye poore API bill ka 4–12× hai.

**Aur problems:**
- **Hinglish ke liye koi ready open model nahi.** Whisper base pe ~30% WER. Nemotron 3.5 mein en-IN locale nahi. Sabse achha Hindi STT (Sarvam Saaras) API-only hai.
- **Serverless GPU (Modal / RunPod)** pe 30–45 s cold start hai aur India region nahi. 30 min live interview ke beech ye nahi chalega.
- **Licence traps:**
  - XTTS-v2 aur F5-TTS weights **non-commercial** hain.
  - Piper voices ka licence har dataset ka alag hai.
  - Orpheus / Veena / Sesame Llama pe bane hain, Llama terms check karo.
  - Chatterbox Aug 2026 se unmaintained hai.
  - NVIDIA NIM production mein $4,500/GPU/yr leta hai. NeMo se open checkpoint chalao, wo free hai.

**Kab self-host karo:** (a) volume ~5,000+/month ho, (b) data India ke bahar bilkul na jaa sake **aur** Sarvam latency fail ho, ya (c) Hinglish fine-tune khud karke accuracy jeetni ho.

---

## 7. Hinglish quality: price se pehle ye test karo 🧪

Stacks ke beech $100–250/month ka farak hai, lekin galat transcript ka matlab galat evaluation hai. **POC plan:**

1. **Golden audio set:** 30–50 real-style clips (10–60 s each). Mix rakho:
   - Pure Indian English
   - Hinglish code-switch ("maine Kafka use kiya tha for event streaming")
   - Tech terms (Kubernetes, gRPC, PostgreSQL)
   - Noisy mic aur phone audio
2. **Contenders (live STT):** Deepgram Nova-3 Multi · AssemblyAI U-3.6 Pro RT · Sarvam Saaras v4 · Soniox v6 · AWS Transcribe en-IN.
3. **Measure:**
   - WER aur **tech-term recall** (keyterms on).
   - **Script normalise karo** (Devanagari vs Latin), warna WER galat aayega.
   - p50/p95 final-transcript latency.
4. **TTS blind test:**
   - 5 log, 10 sentences each.
   - Contenders: ElevenLabs Flash · Cartesia · Sarvam Bulbul · Smallest.ai · Polly Kajal.
   - Naturalness rating + time-to-first-audio.
5. **Decide:** jo Hinglish WER + latency target (<1.5 s per turn) pass kare, unmein se sasta.

---

## 8. Billing gotchas (checklist) ⚠️

- [ ] **Sarvam** ka 50% promo **aaj (2026-11-12) khatam**. Sheet full price use karti hai.
- [ ] **Cartesia** overage **default OFF** hai. Enable karo, warna audio hard-stop hoga.
- [ ] **AssemblyAI** streaming idle time bhi bill karta hai. Interview khatam hote hi socket close karo.
- [ ] **Google / Azure** SSML tags ko characters ki tarah bill karte hain. Azure to bina audio bane bhi text bill karta hai (voice/language mismatch pe).
- [ ] **Gladia** self-serve pe model training **default ON** hai. Opt out karo.
- [ ] **AWS Polly Neural** Mumbai region mein available hai ya nahi, ye UNVERIFIED hai (FAQ kehta hai nahi). Pehle check karo.
- [ ] **GST:** Sarvam / E2E invoice pe 18% add hoga. Foreign SaaS pe reverse charge lagta hai (GST-registered ho to credit milta hai).
- [ ] **Not included:** LLM, LiveKit agent minutes / WebRTC / recording, S3. Ye [voice-stack-cost-1000-interviews.xlsx](voice-stack-cost-1000-interviews.xlsx) mein hain.

---

## 9. Blueprint se kya update hua 🔄

| Blueprint (Oct 2026) | Ab (Nov 2026) |
|---|---|
| Deepgram Nova-3 **$0.0048/min** | Ye monolingual/purana rate hai. **Nova-3 Multilingual PAYG $0.0092** + keyterms $0.0013. LiveKit Inference se $0.0058. |
| AssemblyAI Universal-Streaming $0.0025 "sabse sasta" | Usme **Hindi nahi**. Hindi ke liye U-3.6 Pro RT **$0.0075/min** lagta hai. |
| TTS: Cartesia | 500 pe **ElevenLabs Flash** (concurrency headroom + Indian voices). Cartesia challenger rahega. |
| Kokoro (open TTS) | Indian English voice nahi hai. Open option ab **Maya 2 Native** (Apache-2.0, Hindi code-mix) hai. |
| Self-host faster-whisper / Parakeet | Parakeet v3 mein Hindi nahi. Open STT pick ab **Nemotron 3.5 ASR Streaming** hai. |

---

## Sources 🔗

- **STT:** [Deepgram](https://deepgram.com/pricing) · [AssemblyAI](https://www.assemblyai.com/pricing) · [AssemblyAI multilingual streaming](https://www.assemblyai.com/docs/streaming/multilingual-transcription) · [Speechmatics](https://www.speechmatics.com/pricing) · [Gladia](https://www.gladia.io/pricing) · [ElevenLabs API](https://elevenlabs.io/pricing/api) · [Soniox](https://soniox.com/pricing) · [Sarvam](https://www.sarvam.ai/api-pricing) · [OpenAI](https://developers.openai.com/api/docs/pricing)
- **Cloud:** [AWS Transcribe](https://aws.amazon.com/transcribe/pricing/) · [AWS Polly](https://aws.amazon.com/polly/pricing/) · [Azure Speech](https://azure.microsoft.com/en-us/pricing/details/cognitive-services/speech-services/) (prices via [Azure Retail Prices API](https://prices.azure.com/api/retail/prices)) · [Google STT](https://cloud.google.com/speech-to-text/pricing) · [Google TTS](https://cloud.google.com/text-to-speech/pricing)
- **TTS:** [Cartesia](https://cartesia.ai/pricing) · [Inworld](https://inworld.ai/pricing) · [Smallest.ai](https://smallest.ai/pricing/models) · [Murf API](https://murf.ai/api) · [Rime](https://rime.ai/pricing) · [OpenAI deprecations](https://developers.openai.com/api/docs/deprecations)
- **Open source:** [Nemotron 3.5 ASR Streaming](https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b) · [Maya 2 Native](https://huggingface.co/maya-research/maya2-native) · [Indic Parler-TTS](https://huggingface.co/ai4bharat/indic-parler-tts) · [XTTS-v2 licence](https://huggingface.co/coqui/XTTS-v2) · [E2E L4 benchmark](https://www.e2enetworks.com/blog/benchmarking-asr-models-nvidia-l4-parakeet-whisper-nemotron) · [Josh Talks Voice of India benchmark](https://elevenlabsreport.ai.joshtalks.com/)
- **GPU / hosting:** [E2E Networks](https://www.e2enetworks.com/pricing) · [AWS g6.xlarge](https://sparecores.com/server/aws/g6.xlarge) · [LiveKit Inference](https://livekit.com/pricing/inference) · [Modal](https://modal.com/pricing) · [RunPod](https://www.runpod.io/pricing)

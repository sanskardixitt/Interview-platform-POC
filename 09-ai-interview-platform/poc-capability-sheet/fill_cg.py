"""Add STT/TTS options to CG-10 and CG-14 of AI_Interview_POC_Capability_Groups.xlsm.

Steps (all done by editing the sheet XML, so Google/Excel extras survive):
  1. Insert 3 blank option rows under CG-10 (after row 35) and 3 under CG-14 (after
     original row 47), shifting every later row, hyperlink, data validation and the
     table range.
  2. Fill CG-10 rows 33-38 and CG-14 rows 48-53 (empty cells only).

Only sheet1.xml, its rels and table1.xml change; every other zip entry is copied byte-for-byte.
Usage: python fill_cg.py <in.xlsm> <out.xlsm>
"""
import re
import sys
import zipfile
from xml.sax.saxutils import escape, quoteattr, unescape

SRC, DST = sys.argv[1], sys.argv[2]
SHEET = "xl/worksheets/sheet1.xml"
RELS = "xl/worksheets/_rels/sheet1.xml.rels"
TABLE = "xl/tables/table1.xml"

NOTE = "Prices and facts verified on official pages 2026-11-16; ₹ at ₹94/$ (mid-market, 16 Nov 2026); excl. GST/tax."


def shift_ref(ref, after, k):
    """A1-style ref or range: rows > after move down by k."""
    def one(cell):
        col, row = re.match(r"([A-Z]+)(\d+)", cell).groups()
        row = int(row)
        return f"{col}{row + k if row > after else row}"
    return ":".join(one(p) for p in ref.split(":"))


def insert_rows(sheet, table, after, k):
    def move_row(m):
        n = int(m.group(1))
        if n <= after:
            return m.group(0)
        row = re.sub(r'<row r="\d+"', f'<row r="{n + k}"', m.group(0), count=1)
        return re.sub(r'<c r="([A-Z]+)\d+"', lambda c: f'<c r="{c.group(1)}{n + k}"', row)

    sheet = re.sub(r'<row r="(\d+)"[^>]*?(?:/>|>.*?</row>)', move_row, sheet, flags=re.S)

    # New rows copy the styles of the last option row of the group, without its values.
    tmpl = re.search(rf'<row r="{after}"[^>]*?(?:/>|>.*?</row>)', sheet, re.S).group(0)
    blank = re.sub(r'<c r="([A-Z]+)\d+"( s="\d+")?[^>]*?(?:/>|>.*?</c>)',
                   lambda c: f'<c r="{c.group(1)}{{n}}"{c.group(2) or ""}/>', tmpl, flags=re.S)
    new = ""
    for i in range(1, k + 1):
        n = after + i
        new += re.sub(r'<row r="\d+"', f'<row r="{n}"', blank, count=1).replace("{n}", str(n))
    sheet = sheet.replace(tmpl, tmpl + new, 1)

    sheet = re.sub(r'(<hyperlink [^>]*ref=")([A-Z0-9:]+)"',
                   lambda m: f'{m.group(1)}{shift_ref(m.group(2), after, k)}"', sheet)
    sheet = re.sub(r'(<dataValidation [^>]*sqref=")([^"]+)"',
                   lambda m: m.group(1) + " ".join(shift_ref(r, after, k) for r in m.group(2).split()) + '"', sheet)
    table = re.sub(r'(<table [^>]*ref=")([A-Z0-9:]+)"',
                   lambda m: f'{m.group(1)}{shift_ref(m.group(2), after, k)}"', table, count=1)
    return sheet, table


ROWS = {
    # ---------------- CG-10 Speech-to-text ----------------
    33: {
        "D": "Option 1: Deepgram Nova-3 Multilingual (streaming) + keyterm prompting",
        "E": "Subscription Based",
        "F": "Approx. $31.95/month (₹3,003) — 4,500 streaming min (150 × 30 min) × $0.0071/min ($0.0058 promo PAYG + $0.0013 keyterm). Promo has no published end date; at the old list price ($0.0092) it would be $47.25 (₹4,442). $200 free credit (no expiry) covers ~6 months of the POC.",
        "G": "NA",
        "H": "NA",
        "I": "API-based",
        "K": "https://deepgram.com/pricing",
        "L": "Recommended. Low-latency streaming with word timestamps; keyterm prompting for tech terms (Kafka, gRPC, PostgreSQL); India endpoint api.in.deepgram.com (data stays in India); 150 concurrent streams per project on PAYG; LiveKit Agents plugin. Docs list Hindi among Nova-3 Multilingual's 55 languages (language=multi) and say mid-sentence switching is handled natively, but no Hindi-English example or benchmark is published: validate on a Hinglish golden audio set. Optional post-call re-transcription: Deepgram pre-recorded $0.0052/min + keyterm $0.0013 (diarization included) ≈ $29.25/month (₹2,750). "
             "ALSO EVALUATED (monthly @150 interviews): "
             "ElevenLabs Scribe v3 Live $0.22/hour + keyterm add-on ≈ $20–22.50 (₹1,904–2,115) — pricing page lists keyterm at $0.08/hour in the table but $0.05/hour in its FAQ. "
             "Deepgram via LiveKit Inference: same $0.0058/min, billed through LiveKit. "
             "Sarvam, Soniox and AssemblyAI: see Options 4–6. "
             + NOTE,
    },
    34: {
        "D": "Option 2: Amazon Transcribe Streaming (en-IN / hi-IN, Mumbai)",
        "E": "Subscription Based",
        "F": "Approx. $45/month (₹4,230) — 4,500 streaming min × $0.010/min ($0.0001667/sec), single tier, per-second billing, no minimum. Free tier 60 min/month for 12 months (older accounts).",
        "G": "No EC2 inference hosting; pay per streaming minute",
        "H": "NA",
        "I": "AWS-managed API",
        "K": "https://aws.amazon.com/transcribe/pricing/",
        "L": "Same AWS account, region (ap-south-1) and DPA as the rest of the stack; audio stays in India. en-IN and hi-IN supported for streaming. Streaming multi-language identification detects languages that change mid-conversation (needs PCM audio; not usable with custom language models or redaction), but AWS warns accuracy may drop when speakers switch mid-utterance, which is typical of Hinglish: validate on the Hinglish golden set. "
             "OTHER CLOUDS (monthly @150 interviews): "
             "Azure AI Speech real-time $1.00/hour ≈ $75 (₹7,050) — Central India region; continuous language ID for Hinglish is +$0.30/hour. "
             "Google Speech-to-Text V2 standard models (incl. Chirp) $0.016/min ≈ $72 (₹6,768) — Chirp 3 is GA only in us/eu multi-regions; asia-south1 has been in public preview since Nov 2025. "
             + NOTE,
    },
    35: {
        "D": "Option 3: NVIDIA Nemotron 3.5 ASR Streaming 0.6B (open weights) + NeMo",
        "E": "Self Hosted",
        "F": "NA",
        "G": "Approx. $26/month (₹2,472) if the GPU runs only in scheduled interview slots (~23 GPU-hours: 30 slots of 5 interviews × 45 min incl. boot/warm-up = $21.74) + 50 GB gp3 storage ($4.56). Approx. $260/month (₹24,411) if kept on through business hours (264 h).",
        "H": "AWS EC2 g6.xlarge (1 × NVIDIA L4 GPU, 24 GB VRAM, 4 vCPUs, 16 GB RAM), ap-south-1 Mumbai, $0.9664/hr on-demand Linux. Can share the GPU with the CG-14 Option 3 TTS model.",
        "I": "Self-hosted open-weight model",
        "K": "https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b",
        "L": "Licence OpenMDW-1.1: model card says ready for commercial use. Cache-aware streaming with chunk sizes 80/160/320/560/1120 ms. Hindi (hi-IN) FLEURS WER 8.13% at 80 ms with language specified (6.81% at 1.12 s); English only en-US/en-GB, no en-IN. No usable Hinglish model: the only community fine-tune reports 36–41% Hinglish WER and its card records a production QA rejection. No L4 concurrency benchmark published (NVIDIA: H100, Daily: L40S): load-test 5 streams. Serve with open NeMo; NVIDIA NIM in production needs NVIDIA AI Enterprise ($4,500/GPU/year or $1/GPU/hour; free for development/testing). Needs a streaming server, VAD/endpointing and monitoring: ~2–3 engineer-weeks setup. Not recommended over APIs at this volume. "
             "Other open models: Whisper large-v3 (MIT) ~29.7% WER on Hinglish conversational speech (CoSHE-500, per Trelis model card), pseudo-streaming only; AI4Bharat IndicConformer 600M (MIT) strong Hindi, no documented streaming (fine for post-call); maya-research/maya-transcribe (Apache-2.0, ~0.8B) 16.97% WER on a Hindi-English code-mix set. "
             + NOTE,
    },
    36: {
        "D": "Option 4: Sarvam Saaras v4 (real-time streaming) — Indian vendor",
        "E": "Subscription Based",
        "F": "Approx. ₹2,205/month + GST ($23.46) — 4,500 min × ₹0.49/min pay-as-you-go (Sarvam's general speech-to-text rate for real-time, streaming and batch); priced per minute, billed per second.",
        "G": "NA",
        "H": "NA",
        "I": "API-based",
        "K": "https://www.sarvam.ai/api-pricing",
        "L": "Hinglish-first option: Saaras v4 offers a 'codemix' output mode for mixed Hindi-English speech; supports en-IN and Indic languages. Pay-as-you-go allows 20 concurrent WebSocket streams (enough for 5 interviews). Saaras v3 is still the default recommended model, so test v4 explicitly. Real-time latency is not published: measure p50/p95 in the POC. Indian vendor billed in INR; confirm data-residency and retention terms in the DPA. "
             + NOTE,
    },
    37: {
        "D": "Option 5: Soniox stt-rt-v6 (real-time streaming)",
        "E": "Subscription Based",
        "F": "Approx. $9/month (₹846) — 75 audio-hours × $0.12/hour real-time (token-billed: $2.00 per 1M audio input tokens). Optional post-call async transcription ~$0.10/hour ≈ $7.50 (₹705).",
        "G": "NA",
        "H": "NA",
        "I": "API-based",
        "K": "https://soniox.com/pricing",
        "L": "Cheapest API option. Hindi is on the supported-languages list; the v6 changelog (stt-rt-v6 and stt-async-v6, released 2026-11-03) claims stronger recognition of accents, multilingual conversations and language switching within a sentence. Brand-new model version: accuracy on Indian-English/Hinglish is unproven — include it in the golden-set bake-off. Concurrency limits and data-region options are not stated on the pricing page: confirm with Soniox. "
             + NOTE,
    },
    38: {
        "D": "Option 6: AssemblyAI Universal-3.6 Pro Realtime",
        "E": "Subscription Based",
        "F": "Approx. $33.75/month (₹3,173) — 75 hours × $0.45/hour. Billed on WebSocket session duration (idle time counts), so close the socket when the interview ends.",
        "G": "NA",
        "H": "NA",
        "I": "API-based",
        "K": "https://www.assemblyai.com/pricing",
        "L": "Strongest documented Hinglish support among US vendors: streaming docs show an English<>Hindi code-switching example (32 languages). Streaming data is processed only in US and EU AWS regions, so audio leaves India. Note the cheaper Universal-Streaming models do not cover Hindi; use Universal-3.6 Pro Realtime. "
             + NOTE,
    },
    # ---------------- CG-14 Text-to-speech (original rows 45-47 move to 48-50) ----------------
    48: {
        "D": "Option 1: ElevenLabs Flash v2.5 (streaming)",
        "E": "Subscription Based",
        "F": "Approx. $48/month (₹4,512) — ~1.2M chars (150 interviews × ~10 min AI speech × ~800 chars/min) × $0.04 per 1K (Flash/Turbo). Creator plan ($22/month, 10 concurrent Flash requests ≥ our 5) includes usage; confirm how usage beyond the included amount is billed on Creator — if it needs a bigger plan, Pro is $99 (₹9,306).",
        "G": "NA",
        "H": "NA",
        "I": "API-based",
        "K": "https://elevenlabs.io/pricing/api",
        "L": "Recommended. Median model latency ~100 ms (excl. application & network latency); Flash v2.5 supports Hindi (32 languages); Indian-English and Hindi voices in the voice library; commercial use on paid plans; API usage billed in USD. Verify Roman-script Hinglish quality in a blind listening test. "
             "ALSO EVALUATED (monthly @150 interviews): "
             "Murf Falcon 2.1 $10 per 1M ≈ $12 (₹1,128) — concurrency 5 in US-East but only 2 in all other regions (we need 5). "
             "Smallest.ai Lightning v3.1 ~$17.50 per 1M ≈ $21 (₹1,974) — Hindi + Indian-accent voices; pricing page says 15 concurrent streams but API docs say only 1 TTS request processed at a time per account: confirm before relying on it. "
             "Inworld TTS-2 Creator plan $25 (₹2,350), fee given as credit, $20 per 1M — Hindi quality unverified. "
             "Sarvam, Cartesia and Azure: see Options 4–6. "
             "Excluded: Deepgram Aura-2 (no Hindi or Indian-English voices); OpenAI tts-1 / tts-1-hd / gpt-4o-mini-tts (shut down 2027-01-06). "
             + NOTE,
    },
    49: {
        "D": "Option 2: Amazon Polly Neural (voice Kajal, en-IN / hi-IN)",
        "E": "Subscription Based",
        "F": "Approx. $19.20/month (₹1,805) — ~1.2M chars × $16 per 1M. Older accounts: 1M Neural chars/month free for the first 12 months → ~$3.20 (₹301); accounts created on/after 15 Jul 2025 get up to $200 AWS Free Tier credits instead.",
        "G": "No EC2 inference hosting; pay per character",
        "H": "NA",
        "I": "AWS-managed API",
        "K": "https://aws.amazon.com/polly/pricing/",
        "L": "Cheapest managed option on AWS; same account and DPA; Neural voices are available in ap-south-1 Mumbai (Polly docs, feature and region compatibility). Kajal is a bilingual en-IN + hi-IN voice (Neural and Generative), which suits Hinglish, but sounds less natural than ElevenLabs/Cartesia. Generative engine (Kajal, plus Generative-only Arjun and Kiara) is more natural at $30 per 1M ≈ $36/month (₹3,384). "
             "OTHER CLOUDS (monthly @150 interviews): "
             "Google Chirp 3 HD $30 per 1M with first 1M chars/month free ≈ $6 (₹564) — en-IN and hi-IN, streaming supported (no SSML in streaming). "
             "Azure Neural TTS: see Option 6. "
             + NOTE,
    },
    50: {
        "D": "Option 3: Maya 2 Native (open weights, Apache-2.0)",
        "E": "Self Hosted",
        "F": "NA",
        "G": "$0 extra if it shares the CG-10 Option 3 GPU. Standalone: approx. $26/month (₹2,472) in scheduled slots or $260/month (₹24,411) through business hours on g6.xlarge.",
        "H": "Same AWS EC2 g6.xlarge (1 × NVIDIA L4 GPU, 24 GB VRAM) as CG-10 Option 3; model needs ~7.7 GB VRAM for 1 stream to ~11.7 GB for 16 streams (steady), plus ~0.5 GB CUDA context.",
        "I": "Self-hosted open-weight model",
        "K": "https://huggingface.co/maya-research/maya2-native",
        "L": "Apache-2.0: commercial use allowed. Release 1.0 on 2026-10-25 (very new: expect breaking changes). English + 12 Indian languages incl. Hindi; code-mixed CER 3.51% (scorer v2 with code-mix harmonization; 10.60% under scorer v1). Streams in 80 ms frames; p50 time-to-first-audio ~111 ms on one H100 NVL at 224 concurrent streams (~14 ms single stream); L4 not benchmarked. "
             "Other open models: AI4Bharat Indic Parler-TTS (Apache-2.0, Indian-English accents + Hindi) supports chunked streaming via ParlerTTSStreamer but is not built for low-latency live turns; Kokoro-82M has no Indian-English voice. Avoid XTTS-v2 (Coqui Public Model License) and F5-TTS (CC-BY-NC-4.0): non-commercial weights. Setup and maintenance effort as CG-10 Option 3. "
             + NOTE,
    },
    51: {
        "D": "Option 4: Sarvam Bulbul v4 Flash — Indian vendor",
        "E": "Subscription Based",
        "F": "Approx. ₹2,400/month + GST ($25.53) — ~1.2M chars × ₹2,000 per 1M (₹2.00 per 1K) pay-as-you-go, per sarvam.ai/api-pricing. Sarvam's docs pricing page still shows ₹1.00 per 1K (likely the launch promo that ended 12 Nov): confirm the billed rate.",
        "G": "NA",
        "H": "NA",
        "I": "API-based",
        "K": "https://www.sarvam.ai/api-pricing",
        "L": "Indian vendor with Indian-English and Hindi voices; test Hinglish quality in the blind listening test. Sarvam's best-practices guide says romanised Hindi input degrades quality (model trained on native scripts): send native script (Devanagari for Hindi), so the LLM output needs a transliteration step for Hinglish. Concurrency limits and latency are not published: measure in the POC. Pairs with Option 4 of CG-10 for a single Indian vendor; confirm data-residency terms in the DPA. "
             + NOTE,
    },
    52: {
        "D": "Option 5: Cartesia Sonic 3.6 (streaming)",
        "E": "Subscription Based",
        "F": "Approx. $49/month (₹4,606) — Startup plan includes 1.25M credits/month (Sonic = 1 credit per character), which covers ~1.2M chars. Overage ($45 per 1M credits) is off by default.",
        "G": "NA",
        "H": "NA",
        "I": "API-based",
        "K": "https://cartesia.ai/pricing",
        "L": "Low-latency streaming TTS built for voice agents. Sonic 3.6 (snapshot sonic-3.6-2026-08-27) supports Hindi with expanded support for Hindi written in Latin script; mixing Devanagari and Latin script in one transcript is not supported. Startup plan allows 5 concurrent TTS requests = exactly our peak, with no headroom; enable overage or the voice hard-stops at the credit limit. "
             + NOTE,
    },
    53: {
        "D": "Option 6: Azure AI Speech Neural TTS (Central India)",
        "E": "Subscription Based",
        "F": "Approx. $18/month (₹1,692) — ~1.2M chars × $15 per 1M (S1 Neural TTS, same price in Central India).",
        "G": "No VM hosting; pay per character",
        "H": "NA",
        "I": "Azure-managed API",
        "K": "https://azure.microsoft.com/en-us/pricing/details/speech/",
        "L": "Second cloud option with India data residency: Neural TTS (and HD voices) available in the Central India region; en-IN and hi-IN neural voices. SSML markup (except speak/voice tags) is billed as characters. Choose over AWS Polly if voice quality in the blind test is better; adds a second cloud vendor. "
             + NOTE,
    },
}

# Cells that already hold OUR earlier text and must be rewritten (options moved to their own rows).
ALLOW_OVERWRITE = {"L33", "L48", "L49"}

with zipfile.ZipFile(SRC) as z:
    infos = z.infolist()
    data = {i.filename: z.read(i.filename) for i in infos}

sheet = data[SHEET].decode("utf-8")
rels = data[RELS].decode("utf-8")
table = data[TABLE].decode("utf-8")
shared = [unescape("".join(re.findall(r"<t[^>]*>(.*?)</t>", si, re.S)))
          for si in re.findall(r"<si>(.*?)</si>", data["xl/sharedStrings.xml"].decode("utf-8"), re.S)]


def cell_text(cell_xml):
    if 't="s"' in cell_xml:
        return shared[int(re.search(r"<v>(\d+)</v>", cell_xml).group(1))]
    m = re.search(r"<t[^>]*>(.*?)</t>", cell_xml, re.S) or re.search(r"<v>(.*?)</v>", cell_xml, re.S)
    return unescape(m.group(1)) if m else None


sheet, table = insert_rows(sheet, table, after=35, k=3)  # CG-10: new rows 36-38
sheet, table = insert_rows(sheet, table, after=50, k=3)  # CG-14 (was 45-47, now 48-50): new rows 51-53

next_rid = max(int(n) for n in re.findall(r'Id="rId(\d+)"', rels)) + 1
new_rels, new_links = [], []

for r, cols in ROWS.items():
    row_m = re.search(rf'<row r="{r}"[^>]*>(.*?)</row>', sheet, re.S)
    assert row_m, r
    row_xml = row_m.group(0)
    for col, text in cols.items():
        ref = f"{col}{r}"
        cell_m = re.search(rf'<c r="{ref}"( s="\d+")?[^>]*?(?:/>|>.*?</c>)', row_xml, re.S)
        assert cell_m, ref
        current = cell_text(cell_m.group(0))
        if current == text:
            continue  # already correct (e.g. uploaded earlier)
        assert current is None or ref in ALLOW_OVERWRITE, f"{ref} has someone else's content: {current!r}"
        style = cell_m.group(1) or ""
        new_cell = (f'<c r="{ref}"{style} t="inlineStr"><is><t xml:space="preserve">'
                    f"{escape(text)}</t></is></c>")
        row_xml = row_xml.replace(cell_m.group(0), new_cell, 1)
        if col == "K" and not re.search(rf'<hyperlink [^>]*ref="{ref}"', sheet):
            rid = f"rId{next_rid}"
            next_rid += 1
            new_rels.append(f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/'
                            f'officeDocument/2006/relationships/hyperlink" Target={quoteattr(text)} '
                            f'TargetMode="External"/>')
            new_links.append(f'<hyperlink r:id="{rid}" ref="{ref}"/>')
    sheet = sheet.replace(row_m.group(0), row_xml, 1)

assert sheet.count("</hyperlinks>") == 1
sheet = sheet.replace("</hyperlinks>", "".join(new_links) + "</hyperlinks>")
rels = rels.replace("</Relationships>", "".join(new_rels) + "</Relationships>")
data[SHEET] = sheet.encode("utf-8")
data[RELS] = rels.encode("utf-8")
data[TABLE] = table.encode("utf-8")

with zipfile.ZipFile(DST, "w") as out:
    for i in infos:
        out.writestr(i, data[i.filename], compress_type=i.compress_type)
print("wrote", DST)

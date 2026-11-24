# Codec, resolution and re-upload guide

Everything here is about one question: **how do I end up with the best
possible quality after a platform has had its way with my video?**

No prior knowledge assumed. If you only read one thing, read the next box.

---

> [!IMPORTANT]
> **Every platform re-encodes everything you upload.** YouTube, Instagram,
> TikTok, X — all of them. You cannot upload a file so good it is left
> alone.
>
> So the goal is never "upload the perfect file". It is **hand the platform
> the healthiest possible source, and avoid damaging it yourself on the way
> there.**
>
> That is the entire reason anYTrim never re-encodes a clip.

---

## 1. Why re-encoding hurts, in one minute

Video compression is lossy. Every time a video is encoded, detail is thrown
away permanently — and the next encode throws away detail from the *already
damaged* version. This is **generation loss**, and it compounds.

```
Original  →  YouTube's encode  →  your edit's encode  →  YouTube again
   100%            ~80%                  ~65%                ~50%
```

Those numbers are illustrative, not measured — but the shape is right, and
every step is irreversible.

A normal "cut a clip" workflow in a video editor adds one of those steps for
no reason at all: you are re-encoding the whole clip just to change where it
starts and ends.

**anYTrim removes that step entirely.** A clip is copied out of the source
byte for byte. The arrow from "YouTube's encode" to "your clip" is free:

```
YouTube's encode  →  anYTrim clip  →  YouTube again
      ~80%              ~80%              ~65%
                   (identical)
```

You keep a whole generation. That is the single biggest quality win
available to anyone making clips, and it costs nothing.

---

## 2. What YouTube actually gives you

When you fetch a link, the stream list is not arbitrary — YouTube encodes
each video several times over, and **which codecs exist depends on the
resolution**.

| Resolution | Codecs available | Notes |
|---|---|---|
| 144p – 1080p | **H.264**, VP9, AV1 | H.264 is the universally compatible one |
| 1440p (2K) | **VP9, AV1 only** | No H.264 above 1080p, anywhere |
| 2160p (4K) | **VP9, AV1 only** | |
| 4320p (8K) | **AV1 only** | Rare |

> [!NOTE]
> **There is no H.264 above 1080p on YouTube.** This surprises people
> constantly. If your editing software insists on H.264, 1080p is your
> ceiling — and that is YouTube's decision, not anYTrim's.

### What the three codecs are

| Codec | Age | Efficiency | Plays everywhere? | Edits easily? |
|---|---|---|---|---|
| **H.264** (AVC) | 2003 | Baseline | Yes, universally | Yes |
| **VP9** | 2013 | ~30% better than H.264 | Mostly | Poorly |
| **AV1** | 2018 | ~30% better than VP9 | Modern devices | Poorly |

"Better" means *the same visual quality in a smaller file*. A 4K AV1 stream
at 20 Mbps looks like H.264 would at roughly 40 Mbps.

---

## 3. Which stream should I pick?

| Your goal | Pick | Why |
|---|---|---|
| **Clip and re-upload** | Highest resolution available (usually **AV1 4K**) | Best source, and anYTrim will not re-encode it |
| **Archive it** | Highest resolution available | Same reasoning; storage is cheap |
| **Edit in Premiere / Resolve / CapCut** | **1080p H.264** | The only format that scrubs smoothly without extra work |
| **Edit at 4K anyway** | 4K AV1 + proxies or a mezzanine | See §6 |
| **Watch on a phone or old laptop** | 1080p H.264 | Hardware decoding, no battery drain |
| **Just the audio** | Opus, "original" format | See §7 |
| **Save space** | 720p H.264 | Noticeably smaller, still fine on a phone |

In anYTrim the **Best** quick-pick does this for you. Use **1080p H.264**
when you know the file is going into an editor.

---

## 4. The biggest lever on re-upload quality: resolution

This is the part most people get wrong, so it gets its own section.

YouTube chooses **how hard to compress your upload based on the resolution
you give it.** Uploads above 1080p are encoded with VP9 and AV1 at
generously higher bitrates. Uploads at 1080p and below mostly get H.264 at a
lower bitrate.

The consequence is counter-intuitive:

> **Uploading a 1440p or 4K file produces a better-looking video even for
> someone watching it at 1080p.** The 1080p rendition is derived from a
> higher-quality encode.

So, in order of impact:

1. **Upload the highest resolution you have.** Do not downscale 4K to 1080p
   "to save time". It costs you quality for no benefit.
2. **If your clip is 1080p, consider upscaling to 1440p before upload.** This
   adds no real detail, but it moves you onto the better encoding ladder.
   This is a genuine trick, widely used — and the one case where adding an
   encode step can be worth it.
3. **Codec of the uploaded file barely matters.** H.264, VP9 and AV1 are all
   accepted and all re-encoded. Do not re-encode *to* AV1 hoping for gentler
   treatment — it buys nothing and costs you a generation.

> [!TIP]
> **Do not re-encode a 4K AV1 clip to AV1 before uploading.** It is already
> AV1. Re-encoding it is pure loss with zero upside. Upload the clip anYTrim
> produced, exactly as it is.

---

## 5. Platform cheat sheet

| Platform | Upload this | Notes |
|---|---|---|
| **YouTube** (landscape) | Highest resolution you have, as-is | 4K/1440p get the better codec ladder |
| **YouTube Shorts** | 1080×1920 vertical, up to 3 min | Needs reframing, which does mean a re-encode |
| **Instagram Reels** | 1080×1920, H.264 | Compresses hard; start from the best source |
| **TikTok** | 1080×1920, H.264 | Compresses hardest of all |
| **X / Twitter** | 1080p, H.264, mp4 | Strict limits; 1080p is effectively the cap |
| **Twitch / Kick VOD** | Whatever you streamed | Your encoder settings matter more than the file |
| **Discord** | 720p–1080p H.264 | Upload size limits bite first |

Anything requiring vertical reframing or captions **will** be re-encoded —
that is unavoidable, because the pixels genuinely change. Do that step last,
once, from the lossless clip.

---

## 6. Editing: why 4K feels broken in Premiere

AV1 and VP9 are **long-GOP** codecs: most frames are stored as differences
from other frames, so the computer must decode a run of frames to show you
any single one. That is great for file size and terrible for scrubbing.
Dragging the playhead feels like wading through treacle, even on a fast
machine.

Three ways out, best first:

1. **Edit at 1080p H.264.** Download that stream instead. No conversion, no
   proxies, no fuss. Right answer for most people.
2. **Use proxies.** Premiere and Resolve can generate low-resolution stand-ins
   for editing and swap the originals back for export. Built in, free.
3. **Convert to a mezzanine codec** (DNxHR or ProRes). These store every
   frame independently, so they scrub instantly, and they are visually
   lossless — at roughly **10× the file size**. A 5 GB clip becomes 50 GB.
   Use this when you need frame-exact cuts.

> [!NOTE]
> Point 3 is also the honest answer to anYTrim's one limitation: a lossless
> cut can only begin on a keyframe, so IN points snap backwards by a second
> or two. If you need frame-exact IN points, an intra-frame mezzanine in a
> real editor is the correct tool. anYTrim will not pretend otherwise by
> quietly re-encoding.

---

## 7. Audio

| Codec | Typical bitrate | Verdict |
|---|---|---|
| **Opus** | 128–160 kbps | Best quality per bit. YouTube's default. |
| **AAC** | 128–256 kbps | Slightly worse at the same bitrate, plays everywhere |
| **MP3** | 128–320 kbps | Only if something old demands it |
| **FLAC / WAV** | Huge | Pointless here — the source is already lossy |

Opus at 128 kbps sounds better than AAC at 128 kbps; roughly 1.3× more
efficient. anYTrim's stream ranking accounts for this, which is why it may
pick a 117 kbps Opus track over a 129 kbps AAC one.

**Set the audio format to `original`** unless you have a reason not to. It
saves the stream exactly as served, with no conversion. Choosing `mp3` or
`flac` re-encodes an already-lossy track — `flac` in particular gives you a
large file that is losslessly preserving *existing damage*.

### Container: mkv or mp4?

| | Use |
|---|---|
| **mkv** | Default. Holds Opus, VP9, AV1 and subtitles without complaint. |
| **mp4** | When a tool or platform demands it. **Cannot hold Opus reliably** — pick an AAC track if you need mp4. |

Every major platform accepts mkv uploads. "mp4 is safer" is folklore.

---

## 8. Putting it together

**The clean workflow for clipping and re-uploading:**

1. Fetch the link. Pick the **highest resolution** on offer (AV1 if present).
2. Download it, or clip straight from the URL to fetch only the ranges you
   want.
3. Set your IN and OUT points. anYTrim cuts them as a **stream copy** — no
   re-encoding, seconds not minutes, and no quality lost.
4. Upload the clip **exactly as it came out**. Do not "convert to mp4 just in
   case". Do not re-encode to AV1. Do not downscale.
5. Only if you need captions, a vertical crop or an overlay: do that once, in
   an editor, starting from the lossless clip — so you spend exactly one
   generation instead of two.

**The result:** your upload carries one less round of compression than
everybody doing the same thing through a conventional editor.

---

## 9. Quick answers

**"Which is best, H.264, VP9 or AV1?"**
For *downloading and clipping*: AV1, because it is the highest quality
available and anYTrim will not touch it. For *editing*: H.264, because
everything can play it smoothly.

**"Should I convert my clip to AV1 before uploading?"**
No. If it is already AV1 you would be re-encoding for nothing. If it is
H.264 you would be spending a generation to no benefit, since YouTube
re-encodes it anyway.

**"Why is my 4K file 5 GB?"**
Because it is 4K. At 20 Mbps, an hour is about 9 GB. Clip first, keep the
clip, delete the master.

**"Is mkv safe to upload?"**
Yes. Every major platform accepts it.

**"My clip starts a bit earlier than I asked."**
Keyframe snapping — see §6 and
[LIMITATIONS.md](LIMITATIONS.md#the-keyframe-constraint). It is the price of
a truly lossless cut, and anYTrim shows you the real start time rather than
hiding it.

**"Does uploading at a higher resolution really help?"**
Yes, and it is the most effective thing you can do. See §4.

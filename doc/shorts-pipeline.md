# Shorts pipeline - catalogue Shorts

How PMST Nepal turns its own music videos into a scheduled run of Shorts. Written 2026-11-19.
Scripts live in `footage/<project>/` (code is tracked; media, `out/`, `fx/` and `footage/personal/` are not).

## Why music Shorts

Channel data (Nov 2026): English "I asked AI" Shorts fail the seed-audience test, while Shorts from our
own songs get 10-30x the views (Tihar Shorts 228-857, fingerstyle 4.5K, Maha Sagar 4.3K). The audience is
Nepali music fans; comments peak 19:00-21:00 NPT, Wednesday and Saturday strongest.

## Steps

1. **Source** - the original upload into `footage/personal/` (Studio -> Download, or Google Takeout).
   No third-party downloaders. Only songs PMST holds the rights to (Saani is out; VTEN interview and CHELI deferred).
2. **Scan** - contact sheet (1 frame / 5 s) + loudness; Whisper small for phrase timings (sung Nepali
   text is unreliable - use timings, never quote it); chroma repetition to find a returning chorus.
3. **Cut** - `make_shorts.py`: 1080x1920, 4:5 crop of the picture (letterbox measured with cropdetect) on a
   blurred copy, hook at y 58 / 142 (auto-fit), credit at y 220, nothing below y 1610. Start/end snap to the
   quietest 20 ms within +-1 s. Audio: adeclick, lowpass 17k, loudnorm -14 LUFS, oversampled limiter 0.63,
   AAC 256k (true peak stays under -1). First second must be bright - swap cuts if it opens dark.
4. **Review** - `skills/yt-review/review.py cut out/<id>.mp4 --lead 0` must score 100 (true peak, black
   frames, stillness), then look at the frame sheet.
5. **Package** - `lineup.py`: title, first line, credits + full-video link, category 10, `ne`,
   `containsSyntheticMedia: false`. Hooks and titles claim only what is verifiable (view counts, names).
6. **Upload + schedule** - `lineup.py queue <ids>` -> `automation/uploader.py` -> `lineup.py schedule <ids>`
   (thumbnail + publishAt). ~5 uploads a day fit the quota; park the rest in `upload_queue/_hold/` and let
   `batch_upload.py` (Windows task, 03:30 after the quota reset) do them.
7. **Learn** - `yt-insights` tracks each Short's first 72 h and proposes better slots weekly.
8. **By hand in Studio** - set each Short's *Related video* to its full song (not in the API).

## Projects

| Folder | Source | Shorts |
|---|---|---|
| `footage/shorts-9to5/` | 9 to 5 (egFThJ_X2C8) | s1-s4 (office meeting, guitar tapping, trumpet, office party) |
| `footage/shorts-catalog/` | Baini, Garibi, Maha Sagar, Hey Kancha live, Prashant Tamang interview | b1-b3, g1-g2, m1-m2, k1-k2; p1-p3 on hold |

## Schedule (18:45 NPT = 13:00 UTC)

| Date | Short | Video |
|---|---|---|
| Wed 18 Nov | 9 to 5 s4 - office party | s5_0wTejgcE (live) |
| Sat 21 Nov | 9 to 5 s1 - meeting | IPJTq-PpAmw |
| Sun 22 Nov | Baini b1 - piano chorus | gPUlcMzxoYw |
| Wed 25 Nov | Hey Kancha k1 - duet | 7dqZwqwV708 |
| Sat 28 Nov | Garibi g1 - Kathmandu streets | PY01dXoRawI |
| Sun 29 Nov | 9 to 5 s2 - guitar tapping | 8vKL3UGsDTs |
| Wed 2 Dec | Maha Sagar m1 - mountain jam | AZjLnOQoaG8 |
| Sun 6 Dec | Baini b2 - the story's turn | 3FDlz7qUAKQ |
| Wed 9 Dec | Hey Kancha k2 - Dharma Manandhar | J6Gk3u422gE |
| Sat 12 Dec | Garibi g2 - the chorus | _YBpG2LDhO0 |
| Sun 13 Dec | 9 to 5 s3 - trumpet | O9AR3UK1hgk |
| Wed 16 Dec | Maha Sagar m2 - snowfield | xUBoKVQC4_M |
| Sun 20 Dec | Baini b3 - VTEN | uploads 20 Nov 03:30 (task "PMST shorts batch 2") |

Open slots: Sat 5 Dec, Sat 19 Dec, Wed 23 Dec - reserved for the Prashant Tamang Shorts once the owner
picks the moments by ear (Whisper cannot transcribe the interview; the frames show talk as much as singing).
The live schedule is YouTube's; yt-insights may move these after approval - check the dashboard.

## Rules

- Never the same song twice in a row; Baini / Garibi every ~2 weeks; at most one Short a day.
- Credits name the artists and link the full video. Rights first - confirm before cutting someone else's song.
- No claims we cannot verify in hooks or titles ("sings", "the verse everyone knows" were removed for that).

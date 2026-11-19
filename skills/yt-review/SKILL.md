---
name: yt-review
description: >-
  Review a YouTube video before it ships - the script, then the finished cut -
  through seven lenses (algorithm, psychology, motivation, social, cinematic,
  attachment, trust) and the conflicts between them. Use for "review this",
  "is this ready", "will this go viral", "check my script", "check the video
  before I upload", or any episode about to be voiced, generated or published.
---

# yt-review

A video goes out when it survives seven people watching it: the algorithm, a psychologist, a coach,
a friend who shares things, a film editor, a fan of the series, and a sceptic. Each one sees a
different video. This skill is all seven, then the argument between them.

`review.py` measures what can be counted. Run it first - never review from memory of the script.

```bash
python3 review.py script guide/timeline.json        # after voicing: real timings
python3 review.py script script.txt                 # before voicing: "YOU: ..." / "AI: ..." / "[pause 2]"
python3 review.py cut out/ep.mp4 --timeline guide/timeline.json --thumb out/thumb.jpg --sheet sheet.jpg
```

Then **open the contact sheet and look at it**. It is the cut at every beat with YouTube's own
buttons and title shaded red. Nothing that matters may sit in red.

## The two passes

1. **Script pass** - before any voice or avatar is paid for. A wrong beat found here costs a line
   of text. Found after generation it costs credits.
2. **Cut pass** - the finished video, before upload. Picture, sound, safe areas, cover frame.

## The seven lenses

Score each 0-100 from the tool's numbers plus your own judgment on the questions. Every deduction
names the line or the second it is about - "the middle drags" is not a finding, "8.4 s monologue at
0:17" is.

**ALGORITHM - will it be shown?** Viewed-vs-swiped is decided in the first second and % viewed
decides the rest. First word under 1 s, a question open by line two, 30-50 s, a comment prompt at
the end, the search phrase said out loud early (speech is transcribed and read), and a loop seam
that makes the replay feel continuous.

**PSYCHOLOGY - will they stay?** An open loop the viewer cannot close until the payoff; tension then
release (the peak, the held silence, the drop); a pattern break every few seconds - a speaker switch,
a card, a light change; the viewer as the subject ("you"), not the audience. The ending is what they
remember - the peak and the last moment carry the whole video.

**MOTIVATION - will they act?** One action, small, concrete, today. Hope after the low point, never
shame aimed at the viewer: the host may confess, the viewer is only invited. The action comes after
the problem has been felt, never before. A motivational Short with no action is entertainment.

**SOCIAL - will they talk about it?** A comment answerable in one word or a number ("what's your
number", "who won"). One line short enough to screenshot. The host admits something - relatability is
a confession. Optional: a share trigger ("send this to someone who...").

**CINEMATIC - does it feel like a film, not a call?** Something new to see on every line. Rhythm:
short hits against long lines. Silence used on purpose. A visual change for the emotional turn (grade,
light, colour). Sound under the drama (a hit, a heartbeat, the music cutting out). Loudness -14 LUFS.

**ATTACHMENT - will they come back?** The format said the same way ("I asked AI"), the AI's look,
the host's look and the sign-off unchanged. A callback to an earlier episode or a setup for the
next. The host is a person with a problem, not a presenter.

**TRUST - will they believe it?** Every number said out loud is shown worked out, once, in the
review. The title and thumbnail promise is paid in full. The AI-content disclosure is set. The drama is
earned by the content, not faked by the edit.

## The cross-review

The lenses disagree. Most bad videos fix one lens by breaking another. Check these pairs and say which
way you resolved each:

- **Algorithm vs trust** - a sharper hook that the video does not pay off. Trust wins: a broken
  promise is a swipe next time, and the comments say so.
- **Drama vs motivation** - the low point so heavy the viewer leaves sad. The turn must be bigger than
  the drop, and come before the last 25%.
- **Cinematic vs algorithm** - a silence that is beautiful at 0:20 and a swipe at 0:02. Hold beats
  after the hook, never before it.
- **Social vs psychology** - a comment prompt so early it closes the loop. Ask at the end.
- **Attachment vs freshness** - every episode looking the same. Keep the signature (host, AI, format,
  sign-off), change the world around it (light, set, colour, music cue).

## What to hand back

```
SCRIPT|CUT REVIEW  <episode>   VERDICT <n> <band>   weakest <lens>
<lens>  <score>  one line why
...
cross-review: <pair> -> <how it was resolved>
the three fixes, in order:   1. ...  2. ...  3. ...
```

The three fixes are the only part most people read. Each one names where, what, and the lens it
lifts. Then the honest line: what this review cannot know - only the retention chart can
(`/yt-retention` after 48 hours).

## The gate

Nothing here publishes or generates. The last line of every run is the question:
**fix these, or ship it?**

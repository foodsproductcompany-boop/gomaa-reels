# عم جمعة — Uncle Gomaa reels

Original 3D character (white galabeya, taqiyah, mustache, slippers) in the format
"what would X cost if you made it from scratch?" A running EGP counter climbs to an
absurd total. Egyptian Arabic voice-over and captions. 1080x1920, 30 fps, 35–50 s.

Pages (the only two): Instagram **@bttmlazay** (via Windsor.ai) · TikTok **"بتتعمل إزاي؟"** / maxjj557 (via Metricool).

## Runbook for one reel (what each scheduled run does)

1. **Set up.** Clone this repo with push access and `cd` into it. Run `pip install --break-system-packages -q numpy pillow`,
   then `cd r3d && npm install --silent && npx remotion browser ensure && cd ..`.
   That takes a few minutes; run it on its own, before the render.
2. **Topic.** Take the first unused idea in `topics.md`, move it to "Used" with today's date and the slug, and pick the next
   episode number from `episodes/` (e.g. `002-molokhia`).
3. **Script.** Write `episodes/<slug>/script.py`, copying the shape of `episodes/001-ful-sandwich/script.py`:
   - Scene order: `hook` (kitchen, `big=("<total>", 0.0)` so the total shows from frame 0), then `focus` (kitchen, the
     ingredients as props), then 4–5 step scenes with `add`, `add_at` (0.6–0.75) and `step="الخطوة N • ..."`, then `reveal`
     (`bg="reveal"`, `big=("<total>", 0.3)`, the dish as the prop), then `comments` (`bg="street"`).
   - The `add` values must sum exactly to the hook total. The jumps escalate, from realistic costs to absurd ones
     (a dam, a whole ship, the moon...).
   - Add a `say=` line to each scene. It is the spoken Egyptian Arabic, with numbers written as words (e.g. "بخمسمية مليار").
     `caps` are 2–4 short caption chunks; wrap highlighted words in `*...*`.
   - Sets that exist in 3D: `kitchen`, `field`, `desert`, `space`, `reveal`, `street`. Use only these.
   - Props must exist in `PROPS` in `kit/lib.py`. A new dish needs a new `prop_<name>()` function there: PIL
     shapes on `canvas()`/`down()`, like `prop_sandwich`. Kitchen scenes take up to 3 props. In field/desert scenes, `dam`,
     `olive` and `olive2` are real 3D models; `sign` and the others are cards.
   - Set `COMMENTS` to 6 short Egyptian suggestions for next dishes.
   - Rules: original and funny, no real people, brands or copyrighted characters, no business promotion, nothing
     insulting about any group. Never repeat a topic from `topics.md`.
4. **Voice.** ElevenLabs connector: `creative_create_flow` once, then `creative_generate_speech` once per scene `say`
   (`voice_id="IES4nrmZdUBHByLBde0P"` Haytham, `model_id="eleven_v4"`, `generations_count=1`, same `flow_id`).
   Skip `comments`: copy `episodes/001-ful-sandwich/vo/comments.wav` instead. Read the finished takes with
   `creative_get_flow_run_status`. Download each `media[].url` with curl to `episodes/<slug>/el/<scene_id>.mp3`,
   then run `kit/prep_voice.sh episodes/<slug>`.
5. **Render.** Run `kit/run.sh episodes/<slug>` (8–10 min) to get `videos/<slug>.mp4`. Pull 5 frames with ffmpeg and look at them.
   Check that the character is in frame, the captions read right-to-left correctly and the counter is not clipped.
6. **Publish the file.** `git add episodes/<slug> videos/<slug>.mp4 topics.md && git commit && git push`.
   Public URL: pin it to the commit, because `main` URLs can 404 for a few minutes after a push:
   `https://raw.githubusercontent.com/foodsproductcompany-boop/gomaa-reels/<commit sha>/videos/<slug>.mp4`
   (`git rev-parse HEAD`). Check that `curl -sI` returns 200.
7. **Approval.** Send the video to the user (SendUserFile) with the caption. Send a push notification too.
   Post **only after the user replies "post"** (or approves) in that session.
8. **Post** (Windsor.ai for Social Media, `execute_action`):
   - Instagram: connector `instagram`, account `17841457254297789`, action `create_video_post`,
     params `{video_url, caption, is_ai_generated: true, share_to_feed: true}`.
   - TikTok: **Metricool** (not Windsor, which TikTok refuses for GitHub URLs). `createScheduledPost` with blogId `8641644`
     (only network: TikTok maxjj557), date about 3 min ahead (Africa/Cairo), `media: [raw URL]`, `providers: [{"network":"tiktok"}]`,
     `text` = caption, `tiktokData: {privacyOption: "PUBLIC_TO_EVERYONE", title: <short title, required>, isAigc: true, ...}`.
     Metricool copies the file and uploads it to TikTok itself. Check `getScheduledPosts` about 5 min later for "Published".
   - Add a line to `posts.md` (date, slug, results/ids) and push.

## Caption template
```
<hook question with the absurd total> 😳 الحلقة الجاية نعمل إيه؟ اكتبها في الكومنتات 👇
#بتتعمل_إزاي #عم_جمعة #مصر #ضحك #<dish>
```

## Layout
- `kit/lib.py`: props, caption text, the per-frame timeline (counter, expressions, mouth from the voice). `kit/export3d.py`
  exports the timeline and props for 3D. `kit/audio.py` builds the mix (voice, darbuka beat, cha-ching, pops).
- `r3d/`: Remotion + three.js project. `src/Video.tsx` holds the sets, cameras, the Uncle Gomaa model (`Host`) and the HTML captions.
- `episodes/<slug>/`: `script.py`, `el/` (ElevenLabs mp3), `vo/` (trimmed wav).
- `videos/`: finished reels (public URLs for posting).

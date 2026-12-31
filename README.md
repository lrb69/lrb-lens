# Lrb-Lens

**Watch an anime fight, see how long every drawing stays on screen, and ask why it feels so fast.**

### [Try it live: lrb-lens.vercel.app](https://lrb-lens.vercel.app)

The trained model, Koma, is on Hugging Face in two versions, one for most clips and one for fire and smoke:
[HailLRBSama/koma](https://huggingface.co/HailLRBSama/koma)

![Lrb-Lens showing a Jujutsu Kaisen fight as a manga page, with a timing strip and a bar for each character below](docs/jjk-fight-page.jpg)

Animation is drawn, and artists choose how long each drawing stays on screen. A new drawing in
every frame ("on ones") looks smooth and fast. Holding each one for two or three frames ("twos",
"threes") looks snappier, and a long hold is a pause. Lrb-Lens measures this and explains it.

## What it does

- **Redraws the video as manga** while it plays, with ink lines and dots, on the graphics chip (WebGL)
- **Shows every drawing as a box**, as wide as the time it stays. Slide along it, or type a frame number
- **Shows who is on screen**, with a bar for each character under the boxes. Press a name to jump to the next time they
  appear
- **Answers questions** through an AI agent called Lrb, such as why a punch feels fast or how much screen time someone
  gets. Buttons jump to the frame he means
- **Checks his numbers.** Code compares every number about a clip with the measurements before you see it, and the page
  says when his first try didn't pass
- **Times your own clip.** Upload up to 10 seconds, tick a box if it has lots of fire or smoke, and Koma measures it live
- **Full screen.** The whole clip fills the screen, with the timing strip over the bottom, which fades when the mouse is
  still. Space plays, and the arrow keys go one drawing at a time. iPhones only allow full screen for plain videos, and this
  one is drawn on a canvas, so there the page itself changes to fill the screen
- **Explains itself.** A short, skippable tour shows what each part does. I added it after the first person to try the
  site found it overwhelming
- **Three looks:** Fight page, Flashback and Shoujo petals. It works on laptops, Android and iPhone

| Ask Lrb | Try your own clip |
|---|---|
| ![The chat, answering whether the fight ever uses ones](docs/jjk-chat.jpg) | ![The upload box, with Koma halfway through measuring a clip](docs/jjk-upload.jpg) |

| Flashback | Shoujo petals |
|---|---|
| ![The black Flashback look](docs/jjk-flashback.jpg) | ![The pink Shoujo petals look](docs/jjk-shojo.jpg) |

**Full screen**

![The whole clip in full screen, with the timing strip over the bottom](docs/jjk-full-screen.jpg)

## How it works

```
A question from the website (FastAPI) or the terminal
     |
  Agent (Gemini)  <-- MCP -->  Tools  -->  Koma, the timing model
     |                           |
     |                           +------>  Scene notes: who is on screen
     |
  Claim checker   -- something wrong? back to the agent, at most twice
     |
  Answer, marked as checked or shown with a warning
```

| Part | What it does |
|---|---|
| **Koma** (`lens/network.py`) | A small PyTorch model I trained. It decides whether each frame shows a new drawing |
| **Scene notes** (`scenes/`) | Who is in every drawing and what they do. Gemini wrote the first draft, and I corrected it |
| **Tools** (`server.py`) | Seven MCP tools, such as `analyze_clip` and `get_scene`. Any app that supports MCP can use them |
| **Agent** (`lens/agent.py`) | Gemini chooses the tools, reads the results and explains them in plain words. If one Gemini model is busy, a second one takes over |
| **Claim checker** (`lens/checker.py`) | Code that compares every number in an answer with Koma's measurements and the scene notes |
| **Website** (`web/`) | A FastAPI server, with a page in plain HTML, CSS and JavaScript |

**On the live site**, Koma has already measured our own clips on my computer, and only visitors' uploads are measured
there. A light version of Koma does that with NumPy, so the server on Vercel needs no PyTorch. Redis counts the questions
and uploads. Koma's report and the scene notes are sent along with each question, so the agent only needs the tools to look
at a picture or at another clip.

## Koma, the timing model

Koma is the Japanese word for a single frame. The model is five 1D convolutional networks whose
answers are averaged. It never sees the picture. It reads 14 numbers that describe how much really
changed between two frames, after rain is removed and camera movement is undone.

It was trained on 1,179 frame pairs that I labelled by hand, from 7 clips.

| Test | Pairs | Rules | Koma |
|---|---|---|---|
| Training clips, each hidden in turn | 1,179 | 90.1% | **94.7%** |
| New scenes from a show it had trained on | 223 | **94.6%** | 91.9% |
| A show it had never seen, one fight clip* | 162 | 90.7% | **93.2%** |

"Rules" is a hand-written baseline, and it beat Koma on the new scenes. Always giving the most common
answer scores 61.0% there. After that test I added a check for completely frozen shots, which raises
Koma to 96.0% on the same scenes. I report 91.9% because I made the check after seeing the mistakes.

\* An AI labelled this clip, not me: Claude, with the frames shuffled, before Koma was run. On another clip that
I had already labelled, we agreed on 114 of 116 pairs. Koma's lead over the rules here is only 4 pairs. Always giving
the most common answer scores 60.5%. Its labels are the
`new_fight.mp4` rows in `data/labels.csv`, and Koma is never trained on them.

**Where it goes wrong:** 10 of its 11 mistakes on that clip came from one situation, a character standing still while
fire and smoke burn behind him. Koma counted the moving background as a new drawing. It got 2 of those 12 pairs
right, and 145 of the 145 ordinary ones.

My first network, trained only on generated stick figures, scored 65.7% on two held-out clips.

### Koma for fire

Flames change on every frame, even behind a held drawing, so Koma kept calling still characters new drawings. I first trained
it on 14 more clips, but that barely helped with heavy fire. The problem wasn't the amount of data. Koma's 14 numbers
describe the whole picture, so it couldn't tell the flames from the character.

Characters are drawn with dark outlines, and fire usually isn't. So a second version, `koma_fire.npz`, also reads 8
measurements of the outlines and of the parts that aren't fire-coloured (`lens/lines.py`). It was trained on 2,840 labelled
pairs from 21 clips.

| Test clip | Pairs | Koma | Koma for fire |
|---|---|---|---|
| Heavy fire | 104 | 37 | **65** |
| Dark scene | 107 | 78 | **103** |
| Smoke | 117 | 108 | **109** |
| Calm scene | 76 | 75 | 75 |
| **All 4 new clips** | 404 | 73.8% | **87.1%** |
| 3 older test clips | 385 | **94.8%** | 92.7% |

The code is in `training/train_fire.py`. It measures the 21 clips, trains the same five small networks with 22 numbers
instead of 14, saves the model and prints the scores for each test clip. I ran it again from the start, and it made exactly the
same model as the one on the site.

Neither is better everywhere, so visitors choose with a tick box. I tried switching by colour instead. It looked perfect on
the training clips and failed on the test clips. Heavy fire is still hard: always answering "held" would get 99 of those
104 pairs right. These test clips were used more than once while I worked on it, so a fresh test could score lower.

### Small, faraway mouths

A mouth that talks far from the camera is only a few pixels, and both versions missed it. So uploads get one simple rule: if
98% of the picture is perfectly still and one tiny spot changes sharply, it counts as a new drawing. On the clip where I
noticed this, Koma went from 148 to 160 of 161. The rule can mistake a glint, such as light on an earring, for a new drawing.
Across the 7 test clips above it costs 4 pairs of 789, and 3 with the fire version. The table is from before this rule.

## Uploading a clip

Visitors can upload a clip of up to 10 seconds and 20 MB, twice a day. The file is checked by its first bytes, measured, and
deleted straight away. The live server has no PyTorch, so I rewrote Koma's prediction in NumPy (`lens/light.py`). It gave the
same answer as PyTorch on all 3,862 frame pairs I compared.

- **Big files.** Vercel's free plan can't send more than 4.5 MB to a server. A clip over 4 MB goes into a private Vercel Blob
  store first, with a signed pass that is only good for that one file for 10 minutes. The server fetches it, deletes it, and
  then measures it. If a visitor cancels halfway, Vercel deletes it within a day
- **Limits.** 2 clips a day for each visitor, 40 for the whole site, and 15 of those over 4 MB, which keeps it free to run.
  A clip over 4 MB counts even if it fails, so one visitor can't use up all 15
- **Lrb and uploads.** Gemini never gets the video. Lrb gets only Koma's report, which the server signed so that nobody can
  change it, and the claim checker works as usual. He can't say who is in an uploaded clip
- **The name.** Visitors can type a name for their clip, and it goes on the book's spine exactly as they typed it

## Scene notes: who is on screen

Koma knows nothing about characters. To answer "How much screen time does Maki have?", I needed something else:

1. **Gemini looks at every drawing** in a shot at once, with a short description of each character, and says who is
   there, how clearly, and what they do (`scenes/look.py`).
2. **I check it** on a page made for that (`scenes/check.py`). It puts the shots where Gemini never saw someone clearly
   first, because that is where it guesses.
3. **Only the corrected notes are used.** The agent never identifies anyone by itself.

| Clip | Is this character in this frame? Gemini's first draft, compared with my final notes |
|---|---|
| JJK 1 | 97.9% |
| JJK 2 | 97.8% |
| Sword of the Stranger 1 | **85.3%** |
| Sword of the Stranger 2 | 99.4% |
| Superman | 98.4% |
| **All 769 frames** | **95.8%** |

A good average hid a bad mistake. In one shot of Sword of the Stranger 1 you see only hands and a sword, and Gemini gave
them to the wrong man. That made his screen time 24% instead of 8%. The page had marked that shot as one to look at
closely.

I corrected Gemini's draft instead of starting from nothing, so I may have missed some of its mistakes, and the real
score may be lower. Claude helped me check difficult drawings. Expressions were the weakest part, so the agent only says
that someone "looks" angry.

## One agent or a team of three?

Many AI projects use several agents. I wanted to know if that helps here, so I built both and measured it.

- **One agent** reads Koma's report and the scene notes, and answers.
- **The team** (`lens/team.py`, built with LangGraph) has a leader who asks a timing agent and a scene agent. They work at
  the same time and see only their own data. The leader combines what they find.

Both got the same 24 questions, model, notes and claim checker. I set the rule before seeing any result: the team wins
only with at least 3 more right answers, because it costs more.

| 24 questions | One agent | Team of three |
|---|---|---|
| Right, marked by code | 22 | 23 |
| Right, after reading every answer | 23 | 23 |
| Typical time | **3.0 s** | 8.3 s |
| Gemini requests for each question | **1.4** | 8.1 |
| First draft had a mistake | **5** | 11 |

**One agent won, so that is what runs on the website.** The notes for a short clip fit in one request. Splitting them up
only added messages, and with them more chances to make a mistake. A team may still make sense when there is too much for
one agent to read.

The code marked "slower than shot 3" as wrong for "is it the fastest one?", although it answers the question. That is the
one answer I changed. Both missed the same question: asked how many holds there are, they said where the hold is, but not
that there is only one.

This is a small test, run once. Claude, who helped build both versions, also wrote the questions. The answers were fixed
in advance, and neither version was changed during the test. Every question and answer is in `tests/`.

## The agent

These scores are from before the website, the scene notes and some later changes to its instructions.

| Test | Answered correctly |
|---|---|
| Practice questions, first run | 26 of 28 marked automatically, 28 of 28 after checking the two misses by hand |
| **Final questions, never seen before, run once** | **8 of 9** |

Four more questions were open anime chat, which I judged myself. All four were good. The agent has since been
limited to animation only.

The final questions included spelling mistakes, Hindi, and clips that don't exist. The miss: asked
"Since fight1 has 12 shots, which one is the busiest?", it picked the right shot but never said that
the clip has 5. It is now told to correct false facts first. The score is from before that change.

"Correct" means that the answer matches Koma. It does not mean that Koma is always right.

### Did the claim checker help?

I read every draft from all three runs, because my own report first counted its false alarms as wins.

| Run | Questions | Answers with a wrong fact, first draft | After the checker |
|---|---|---|---|
| 1 | 31 | 3 | 1, shown with a warning |
| 2 | 31 | 0 | 0 |
| Final | 10 | 0 | 0 |

- Two of the three mistakes were the same one: calling frames 0 to 90 "90 frames" instead of 91.
  Having the tools return the frame count stopped it. Fixing the cause did more than checking for it.
- The checker also did harm. Its false alarms put a warning on one correct answer, and turned an exact
  "82 frames" into a vaguer "90 percent". Both causes are fixed.
- It can catch false statements, but not missing ones, such as the 12 shots above.

The checker now covers screen time too. In the test of 24 questions it put a warning on three correct answers, one from
the single agent and two from the team. It was too strict in three ways, such as not knowing that "the Gorilla" is
"Gorilla". All three are fixed, with tests for right and wrong versions of each.

### What testing it by hand found

The tests above passed, and then using the website like a visitor still found real problems:

| What happened | What I changed |
|---|---|
| It named the wrong characters in a clip | It stopped naming characters until the scene notes existed. Now it only uses the names in them |
| It made up how long a character was on screen, then agreed with me when I pushed back | It must check before agreeing. "Checked" now appears only when something was measured or noted |
| I typed "Hhm" and it showed its private planning | It must use its answer tool, and code blocks planning. That message is now a test |
| A correct answer got a warning, because the checker didn't know how long a single drawing stays | It knows now, with new tests for right and wrong versions |
| The page said "nothing moves" during a hold, but blood and background were moving | I corrected the page after looking at the frames |

### Making it faster

The first live version took 15 and 27 seconds to answer two typed questions.

1. **Fewer calls.** The agent called Gemini about three times per question, mostly to fetch a report of about
   1,000 letters. Sending the report with the question cut three of the next four to one call. It was still slow: one took 33 seconds.
2. **Finding the real cause.** I logged every try. Google's free model kept answering "busy", and my code
   waited 5, 10, then 20 seconds before trying again. One question failed after 46 seconds.
3. **A second model.** Now a busy or slow model is swapped for another free one straight away. The next four
   questions took 5 to 13 seconds, although the first model was busy in three of them.

With Google less busy, one live answer took 1.2 seconds. These are single tries, not averages.

## Keeping it safe

The Gemini key stays on the server, and the build stops if a key is found in the files to publish. Each
visitor gets 10 questions a day, and the whole site gets 130. It also stops at 450 Gemini calls a day, because one question can
need several, so the free limit can't be used up. Suggested questions have saved answers that cost nothing and don't count.

A copy of the site was attacked on purpose before publishing. Fifteen questions that failed on purpose used 45 Gemini
calls without counting once, so now they count. Broken requests are refused, and Lrb's answers are signed so
that nobody can fake the chat history. After uploads were added, a second round of attacks found that an answer from Lrb
could pass as a report from Koma, so each now has its own kind of signature. The limit goes by internet address, so a VPN gets around it, and people
in one office share it.

## Limits

- **A hold does not mean that nothing moves.** Koma counts new drawings, so a fast camera move over one
  painting counts as a hold. In one clip that lasts 18 frames.
- Koma learned from few clips. The main version has been tested on only one clip from a
  completely new show.
- Fire, smoke or other effects moving behind a still character often count as new drawings by mistake. Koma for fire is
  much better at this, but far from perfect, and a little worse on ordinary scenes.
- It misses some new drawings in dark, fast fights and during quick camera moves.
- Koma measures change and does not recognise objects or characters. Who is on screen is only known for the five clips
  on the website, because every new clip needs names, a pass by Gemini and a person to check it.
- Shot cuts are found by hand-tuned rules. They found about 92% of 900 test cuts that I made by joining clips.
- It expects animation at 24 frames per second. Copies at 30 or 60 are converted back. Uploads to
  the website can be up to 10 seconds long, and clips on your own computer up to 2 minutes.
- The claim checker covers timing, frame numbers and screen time. It can't check anything else the agent says, such as
  what a character is doing.
- The agent was tested on 41 questions, and later on 24 more, all written by the people who made it. That is a small test.

## Project structure

```
lrb-lens/
├── ask.py          chat with the agent in the terminal
├── analyze.py      timing report for one clip
├── server.py       offers the tools through MCP
├── lens/           the code behind it all
│   ├── agent.py, checker.py, tools.py, scenes.py   answering questions
│   ├── team.py                                   the team of three, with LangGraph
│   ├── timing.py, shots.py, video.py             reading a clip
│   ├── network.py, measure.py, rules.py, labels.py   Koma
│   └── light.py, lines.py                        Koma without PyTorch, and the fire measurements
├── web/            the website
│   ├── app.py, settings.py                       the FastAPI server
│   ├── start.py, prepare.py, clips.json          opening the site on your computer
│   ├── build.py                                  makes the folder that goes live
│   ├── chat.py, save_answers.py, answers.json    the chat with Lrb
│   ├── storage.py                                where clips over 4 MB wait on the live site
│   ├── upload.py                                 measuring a visitor's clip
│   ├── limits.py, signing.py                     limits and signatures
│   └── site/                                     the page itself
├── scenes/         who is on screen: look.py asks Gemini, check.py is the page to correct it
├── training/       label clips, train Koma and score it
├── tests/          tests for the checker, the agent, the tools, and one agent against a team
├── models/         the trained models
├── data/           the labels: labels.csv and ai_labels.csv for training, test_labels.csv for the 4 new test clips
├── docs/           the pictures on this page
└── archive/        my first attempt, which scored 65.7%
```

## Run it

You need Python 3.13. The clips are not included, because most of them are copyrighted.

```
pip install -r requirements.txt
```

For the agent, create a free Gemini key and save it in a file called `.env`:

```
GEMINI_API_KEY=your-key-here
```

**The website:** put your videos in `web/videos`, named after the ids in `web/clips.json`, such as
`superman.mp4`. The questions and answers there were written for my clips, so change them for yours.

| Command | What it does |
|---|---|
| `python -m web.start` | Open the website. Add `--phone` to try it on a phone on the same Wi-Fi |
| `python -m web.start --no-limit` | The same, with no question limit on your own computer |
| `python -m web.start --team` | Let the team of three answer instead of one agent |
| `python -m web.save_answers` | Save answers to the suggested questions, after you approve each one |
| `python -m scenes.look superman --lite` | Ask Gemini who is on screen in a clip. The names go in `scenes/cast.json` |
| `python -m scenes.check` | Check and correct what Gemini saw |
| `python -m web.build` | Make a `live` folder for Vercel, with only the files the live site needs |

**To put it online:** run the build, then `vercel deploy --prod` inside `live`. The Vercel project needs
`GEMINI_API_KEY` and an Upstash Redis database. Without the database, only the suggested questions work. For uploads over
4 MB, add a private Vercel Blob store with a read-write token.

**The terminal:** put your clips in a folder called `clips`.

| Command | What it does |
|---|---|
| `python ask.py` | Chat with the agent. Your questions, and any frames it looks at, are sent to Google |
| `python analyze.py clips/my_clip.mp4` | Timing report for one clip, with no AI or internet |
| `python -m tests.test_checker` | Try to fool the claim checker, 99 cases (no key needed) |
| `python -m tests.try_tools clip_a.mp4 clip_b.mp4` | Try the MCP tools |
| `python -m tests.ask_questions` | Test the agent. The questions are about my clips, so change them for yours |
| `python -m tests.one_or_team` | One agent against the team, about 20 minutes on the free limit |
| `python -m training.label clips/my_clip.mp4` | Label a clip by hand |
| `python -m training.train` | Train Koma again on its 7 clips |
| `python -m training.train_fire` | Train Koma for fire on its 21 clips, and compare both versions on the test clips |
| `python -m training.export` | Save Koma in the light form that the live site uses |
| `python -m training.score clips/my_clip.mp4` | Score Koma on a labelled clip |

## Related work

Ideas on pan correction and cadence came from studying
[aniSaku](https://github.com/Orken1119/sakugabooru-bot),
[AnimeCadence](https://github.com/tazmannner/ComfyUI-H3-AnimeCadence),
[Ai_Anime_True_60fps](https://github.com/Godzilla9199/Ai_Anime_True_60fps) and
[Chen and Zwicker, 2022](https://arxiv.org/abs/2111.12792). No code was copied from them.

## Licence

The code and both versions of Koma are under the [MIT licence](LICENSE). The anime clips and pictures are not mine, so the
licence doesn't cover them.

## Credits and note

The pictures on this page are from *Jujutsu Kaisen* (animated by MAPPA, manga by Gege Akutami, published by Shueisha). The
website also shows short clips from *Sword of the Stranger* (directed by Masahiro Ando, made by Bones) and *Superman: Terror
on the Midway* (1942, directed by Dave Fleischer, made by Fleischer Studios). Every clip belongs to its creators.

Built with AI assistance. I labelled the first 7 clips, trained Koma, made the design decisions, and tested the site on
real phones.

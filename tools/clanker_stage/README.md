# Clanker Stage

Run `./stage turntable` for a double barrel next to the pointer. The launcher
compiles the Swift sources on first use with the macOS developer tools.
Run `./stage --help` for live commands and frame export.

## Santa Clanker

Run `./stage santa` to let a small robot with rocket boots and questionable
judgment loose on your desktop. He swings from a candy-cane cable, lets go
and backflips to the next perch. His overlays pass clicks through to your apps.

For a companion that reacts to real Clanker Mode turns, run `clank --stage`
in Xonsh. Try `/stage sass` or opt in to short on-screen answer excerpts with
`/stage answers`. See the [Clanker Mode controls](../clanker_mode/README.md#invite-santa-clanker-into-a-conversation-on-macos).

He checks the bounds of the frontmost suitable window on each display before
each leap. If none fits, he uses the display's visible frame. Moving a window
mid-swing leaves the cable in the old spot until the next leap. Restart after
changing the display layout.

The interactive prompt uses prompt_toolkit from the root environment
(`just setup` at the repo root). Press **p Space** to toggle pause immediately,
**f Space** to flip or **h Space** to jump near the pointer. The full command
goes into session history. Use **↑ ↓** to recall it, **Tab** to complete and
**Return** to run the line.

Use **s Space** or type `sass` to toggle wisecracks on pause, resume, flips,
summons and landings. The command works even while Santa is paused.

Press **c Space** or type `close` to rehearse a window close. Clanker
steals the red button from a cartoon window. This runs even while paused.
Your real windows and ⌘W stay untouched. Try `sass` first.

You can also type **flip** to launch early, **here** to aim
for the perch nearest the pointer, **pause** to stop or resume, or **quit**
to close. Press Return after each command. **Ctrl-C** exits immediately.

Piped commands bypass the prompt. For a short scripted visit, run this from `tools/clanker_stage` after the
first build.

```sh
{ sleep 2; echo flip; sleep 5; echo quit; } | ./stage santa
```

Check the swing and landing paths without opening any windows.

```sh
swiftc Santa.swift Santa_test.swift -o /tmp/santa-test && /tmp/santa-test
```

## Fractal

Run `./stage fractal` to grow a colony across the attached displays. The orange
point is its origin. Each glowing tip probes nine directions for clearance,
bends, rests and forks into smaller copies of itself. Tips leave a trail that
takes up space. A trapped tip dies. In modes 1–3 growth rests when no tips remain.

Try **1** and let the colony branch for a few seconds. Press **X** to cut
the origin. Repeat with **2**. The number keys restart with the same random
seed so you can compare the two runs. **R** picks a fresh seed.

- **1 Hub** requires a live origin for every tip to grow.
- **2 Peers** starts by default. Tips outside the cut continue independently.
- **3 Spores** lets forks occasionally seed distant colonies on any display.
- **4 Worlds** isolates each display. Only the first starts with life.

In modes 1–3 the blue line between displays has openings marked in orange.
**P** cycles from porous (24-point gaps about every 180 points) to narrow
(one 10-point gap in the middle) to open. The setting survives a replay.
Branches sense the edge locally. They can miss every gap. Spores can jump it.

Try **P** then **2** to replay the same seed with a narrow opening. If growth
stalls, **Shift-drag** beside the opening to give nearby stems another chance.
Footprints leave the boundary intact. Changing the boundary affects future
growth and leaves existing stems in place.

**Click** to clear a patch, or **Shift-drag** to walk through the colony.
Each footprint removes stems, growing tips and walls within 100 points.
Surviving stems along the rim can bud after a short delay, even when growth
has stopped. Try stepping on the orange origin in each mode.

Pause with **Space** and drag a wall across the route to another display.
Leave a narrow opening and watch which tips find it. Walls block local growth.
Spores can land beyond them. Use **H** for hints and
**Esc** to quit. Restart after changing the display layout.

**↑** doubles the requested speed, **↓** halves it and **U** toggles
uncapped growth. At 1× the target is 18 ticks per second. Each tick gives
every existing tip a turn. Resting and trapped tips add no segments. Watch
segments per second rise as the colony branches, then fall as space runs out.
The display reports measured rates. Busy frames yield to input between ticks.
With the same seed and interventions at the same ticks, changing speed alone
leaves the shape unchanged.

### Can life come back?

Run `./stage fractal`, press **4**, and point at a display to change that world.
These are invented rules for exploring cause and effect. The timings and
ingredients make no predictions about real planets.

1. Wait until both worlds show a buried seed. A colony deposits one when
   it grows to 60 stems. Even a settled colony can send life elsewhere.
2. Press **T** to isolate the worlds. **S** clears the selected surface,
   including walls. The buried seed survives and sprouts after 45 ticks.
3. Pause with **Space**, press **S** and **D** to clear the surface and
   delete its buried seed, then resume. With travel off it stays empty.
4. Press **T** again. A mature, habitable world can repopulate an empty
   one in 90 ticks. The receiving display names the source.
5. Toggle **W** water, **E** energy or **M** raw matter. Missing any one
   suspends growth, arrivals and departures. Existing life survives.
6. Pause and use **S** and **D** on every display. Resume. With no surviving
   source the system stays empty, even with travel on. **A** toggles a
   speculative rule that starts life from scratch after 180 ticks on a
   habitable empty world. It defaults to off. Buried seeds take priority,
   followed by arrivals, then new origins.

The speed controls affect all worlds together. **R** or a number key resets
the experiment, including its resource and travel settings.

The Swift CPU model in `Fractal.swift` resolves competing claims in tip order.
For a CUDA experiment, separate proposals from claims, then compare how many
tips survive when several threads want the same space.

```sh
swiftc Fractal.swift Fractal_test.swift -o /tmp/fractal-test && /tmp/fractal-test
```

## Warps

Run `./stage warps` to follow `increment<<<5, 32>>>`. Each row of threads
is one block containing one warp. Follow the highlighted lane 7 in each block.
All five threads in that column start at 7 and increment to 8.

Press **E** and type an integer expression, then **Return** to apply it.
The preview evaluates the formula locally. It leaves your CUDA source alone.
Use `x` for the lane, `b` for the block, parentheses and `+ - * / %`.
Try `31 - x` to reverse the gradient, `(x % 2) * 31` for alternating stripes
or `b * 32 + x` for 160 distinct outputs. Green brightness tracks absolute
magnitude on one linear scale from zero to the maximum across both checkpoints.
**V** switches between value and block colors. Contested cells show all writers
side by side.

Press **Space** to pause, then **B** to compare layouts at the same instant.
Use **← →** to step, drag the slider to scrub or press **R** to replay.
Playback alternates layouts every ten seconds. The animation illustrates
addresses and program order. It does not measure hardware timing or imply
that the blocks execute simultaneously.

- With five allocated rows and a fixed base of zero, all five warps write
  rows 0 and 1. The stripes show competing writers, even when the values
  agree. Rows 2 through 4 go untouched.
- With ten rows and `base = 2 * blockIdx.x`, each warp owns a pair.
  Write the input to `rows[base].values[i]` and the result to
  `rows[base + 1].values[i]`, where `i = threadIdx.x`.

Read the second layout on the CPU after the default-stream launch.
Here `checkpoints` points to ten device rows allocated with cudaMalloc.

```cpp
Row host[10];
cudaError_t err = cudaMemcpy(host, checkpoints, sizeof host, cudaMemcpyDeviceToHost);
if (err != cudaSuccess) throw std::runtime_error(cudaGetErrorString(err));
printf("Block 3, lane 7: %d -> %d\n", host[6].values[7], host[7].values[7]);
cudaFree(checkpoints);
```

```sh
swiftc Hands.swift Lesson.swift Orbit.swift Easing.swift Diff.swift Algorithms.swift Warps.swift Warps_test.swift -o /tmp/warps-test && /tmp/warps-test
```

## Books

Run `./stage books` to leave a clock running beside two bookcases. At constant
rates of 30,000 input and 700 output tokens per second, how many novels could
the model process or generate in that time? A book here represents 100,000
tokens (roughly 75,000 English words) spread over 300 pages. Every sheet
leaving the left book counts as one page read. Each sheet landing on the
right counts as one page written. Follow the orange pen tip as it draws ten
lines of simulated handwriting on each incoming sheet. At ten seconds that adds up to 900 pages
read and 21 written. These rates illustrate a scenario using a clock,
independent of live model activity. Each case holds 50 books. The totals
continue across cases. Press **Space** to pause, **R** to restart or **Esc** to close.

```sh
swiftc Hands.swift Lesson.swift Orbit.swift Easing.swift Diff.swift Algorithms.swift Books.swift Books_test.swift -o /tmp/books-test && /tmp/books-test
```

## Tokens

Run `./stage tokens` to compare one second of prefill (processing a prompt)
with one second of decode (generating a reply). Each cube represents one token.
The two clocks start together for comparison. In a request, prefill comes first.
The simulation assumes constant rates of 30,000 and 700 tokens per second.

Press **F** to let both stacks reach 30,000 tokens, **R** to replay, or
**Space** to pause. Scrub or use **← →** to step. Press **Esc** to close.

```sh
swiftc Hands.swift Lesson.swift Orbit.swift Easing.swift Diff.swift Algorithms.swift Tokens.swift Tokens_test.swift -o /tmp/tokens-test && /tmp/tokens-test
```

## SeeGit

Run `./stage seegit` to build a tiny Git history. Each new step runs Git in a
temporary repository. **→** advances, **←** revisits a saved view, and **Space**
plays or pauses. Replaying a step never rewrites the repo. Drag the caption,
press **C** to center, or **Esc** to close and remove the temporary repo.

Press **T** to expand the graph. Lines between commits show their ancestry.
Each downward arrow points to the tree that commit records. Read across a row
to compare the same file in different trees. At the merge (6/7), trace the
mint color and worm icon back to different parents. Press **→** and look for
two arrows landing on the same tree. Press **T** again to collapse the panel.

Press **D** to compare the versions of `badge.py` in those same columns.
Each branch edits a different function. The merge creates a new blob containing
both edits. Syntax colors come from `wes.syntax`. Underlines come from the
`wes-diff` word comparison against Start, even for the merge. Press **D**
again for the file list. This view uses the root Python virtual environment.
The graph and file list also work without Python.

To test the demo with real Git and synthetic key presses, run:

```sh
swiftc Hands.swift Lesson.swift Orbit.swift Easing.swift Diff.swift Algorithms.swift SeeGit.swift SeeGit_test.swift -o /tmp/seegit-test && CLANKER_STAGE_SOURCE_DIR="$PWD" /tmp/seegit-test
```

## How the hands move

In [Hands.swift](Hands.swift), each hand has a root node. Rotate that and the
wrist, palm and digits move together. Each finger is a chain of three joints.
The first carries the whole finger, the second carries the last two segments,
and the third carries just the tip. The middle finger's curl goes from one to
zero and back. The second hand starts 65 ms later.

In [main.swift](main.swift), the turntable holds the extended pose while
rotating each hand around its own vertical axis. The live SceneKit view and
the transparent PNG exporter both use the same pose function.

## Live control

Start `./stage live` with a terminal or pipe open. Send one command per line.
Try `turntable`, then `note Side by side.`, then `here` after moving the mouse.
Use `status` to inspect the panel, `hide` to dismiss it or `quit` to exit.

The floating panel ignores clicks. It stays at a screen location across Spaces,
including when you switch apps. It samples pointer position at launch and on
`here`. It has no knowledge of the underlying window, selection or caret.

## See the scene graph in motion

Run `./stage lesson` for a 35-second walkthrough beside the pointer.
It takes apart the actual middle finger, then changes one thing at a time.
Watch the mint tip when the gold base rotates. The tip keeps its position
relative to the pink segment even as it moves across the screen. That is
the central idea of a scene graph. Each node lives in its parent's space.

The last scenes move the light and the camera separately. SceneKit renders
the view through that camera. AppKit places the resulting view on the desktop
and draws the captions.

The caption takes keyboard focus at launch. Press **←** to replay the current
scene or go back one scene within the first 0.8 seconds. **→** advances.
**Space** pauses and reveals a draggable timeline. Press it again to resume.
The lesson waits at the end for **Space** to replay or **Esc** to close.
Drag the caption to move the lesson or press **C** to center it on its display.
Click the caption to regain keyboard control after switching apps.
Only the caption and timeline accept clicks.

Run the playback and scene reset checks with
`swiftc Hands.swift Lesson.swift Orbit.swift Easing.swift Diff.swift Algorithms.swift Lesson_test.swift -o /tmp/lesson-test && /tmp/lesson-test`.

## Local and world coordinates

Run `./stage coordinates` for the next lesson. Pause halfway through the
quarter turn in scene 4. The white tip is always two units along the
finger's own Y axis. Its position in the grid changes as the base rotates.
In scene 7, the orange ring belongs to the world and the mint ring belongs
to the tip. Their parents determine which motion they inherit.

## Counter-rotation

Run `./stage coordinates ':wes:'` to attach the falling-chair emoji to the fingertip.
It loads `~/.local/sync/emoji/person-falling-off-chair-laughing.png` when available.
Run `./stage coordinates ':wes-floor:'` for the sequel from `wes-floor.png`.
A drawn chair stands in if the file is missing. Try another short label in the quotes. In scene 5 the tag rotates locally
by the opposite angle to its parent. Since both turns use the same axis,
their angles add to zero. The tag still travels with the fingertip.

## Pivots

Run `./stage pivot` to compare a 90° spin around the center of the
emoji with a 90° fall around a wheel. The mint point is the pivot.
The orange dots trace the center every five degrees. Each point sweeps
an arc of length `radius × angle in radians`.

## Circular motion lab

Run `./stage orbit`. Press **Space** to freeze the display, then switch
between **2** and **3**. Both give the chair a speed of 2 m/s. Halving
the radius at that speed doubles the inward acceleration. Press **1**
for the baseline. Adjust radius with **← →** and angular speed with **↓ ↑**
or drag the sliders. The caption can be dragged. **C** centers and **Esc** closes.

Mint shows velocity, tangent to the path. Orange shows centripetal
acceleration toward the center. Each arrow has its own scale. Compare
one color across settings. For radius r and angular speed ω, speed is rω
and inward acceleration is rω², equivalently speed squared divided by r.
Each setting describes steady circular motion. Changing a slider sets a
new orbit instantly, without simulating the transition.

## Animation timing

Run `./stage easing`. Both chairs start and finish together. The left
chair moves linearly. Each dot marks a position sampled every 0.2 seconds.
Wider gaps mean more distance covered in the same amount of time.

Press **M** to freeze at one second. Switch between **1** (ease in),
**2** (smoothstep) and **3** (overshoot) without advancing the clock.
Use **← →** to step 0.1 seconds or drag the slider. **Space** toggles
playback, **R** replays, **C** centers and **Esc** closes.

In [Easing.swift](Easing.swift), `position(t)` maps elapsed time as a
fraction of the duration to a fraction of the trip. Overshoot allows that
fraction to exceed 1 before settling back at the destination.

## How wes-diff compares lines

Run `./stage diff` from this directory. The launcher uses the dotfiles
Python environment at `../../.venv`. [diff_lesson.py](diff_lesson.py)
creates two temporary Python files and runs the same Git patch generator,
hunk parser, alignment code and token styling used by `wes-diff -y`.
The seven scenes illustrate this specific edit. Comparing by line number
in scene 2 is a teaching example, not part of Git's algorithm.

Git supplies a unified patch. The two-sided renderer builds old and new
lists for each hunk. Python's SequenceMatcher matches blocks while ignoring
leading tabs and spaces. Here the gap beside log() preserves the match for
load(). Between load() and send(), one line remains on each side. A second
comparison splits those lines into tokens and emphasizes the changed digits.

To see the corresponding terminal views from the dotfiles root, run

```sh
sample=$(mktemp -d)
printf 'def run():\n    load()\n    retries = 2\n    send()\n    close()\n' > "$sample/old.py"
printf 'def run():\n    log()\n    load()\n    retries = 5\n    send()\n    close()\n' > "$sample/new.py"
.venv/bin/wes-diff "$sample/old.py" "$sample/new.py"
.venv/bin/wes-diff -y "$sample/old.py" "$sample/new.py"
```

## Compare Git algorithms

Run `./stage compare` to replay all four examples. Press **1–4** to jump
to a sample, **Space** to pause and scrub, and **← →** to step. Each
chapter shows the inputs, Git's three choices, an overlay, a closer look
at the disagreement and the alignment after `wes-diff -y`.

A colored link joins an old line to the new line Git kept. In the overlay,
blue is Myers, mint is Patience and orange is Histogram. A single algorithm's
links preserve order, so crossing links represent competing interpretations.
The final view shows which lines the renderer paired after ignoring leading
indentation. The lesson compares actual rendered bytes at 120 columns.

1. Repeated calls. Keeping the two ticks or the unique save gives different edit counts.
2. Five letters. All three patches have the same size and keep different subsequences.
3. The built-in `indent-grouped` fixture uses the body of the Xonsh rn command
   with four extra spaces. The diagram selects six rows from the 59-line inputs.
   The counts use all rows. The suffix sp counts leading spaces.
4. Seven ticks. With Git's default three context lines, Myers leaves one
   unchanged tick between hunks. A renderer working hunk by hunk never sees it.

The examples were verified with Git 2.54.0 and three context lines.
To inspect the line pairs and hunk counts from this checkout, run
`../../.venv/bin/python diff_lesson.py compare | jq '.[] | {runs, same}'`.

## How the algorithms choose

Run `./stage algorithms` for five chapters. This mode alone requires
`nvim` and a sibling `devtools.nvim` checkout. The launcher runs
[algorithm_probe.lua](algorithm_probe.lua) in a clean headless process.
The earlier `./stage compare` remains a separate four-sample walkthrough.

Press **1–5** to jump, **Space** to pause and **← →** to step.
The first four chapters compare ABCDA with ACABD, one letter per line.
The matrix and LCS come from the Lua plugin. Git supplies the final
line pairings. The intermediate steps illustrate the algorithms for
these inputs, without instrumenting Git.

1. **LCS**. Each cell holds the longest common subsequence length for
   two prefixes. A match adds one to the upper-left cell. A mismatch
   takes the larger score above or to the left. On this tie the Lua
   traceback goes up and eventually returns ABD.
2. **Myers**. A forward search keeps the farthest reachable point per
   diagonal at each edit cost. A diagonal match consumes both lines for
   free. The shortest path costs 5 + 5 − 2 × 3 = 4. Git's
   [xdiffi.c](https://github.com/git/git/blob/v2.54.0/xdiff/xdiffi.c)
   uses a bidirectional split and can take heuristic shortcuts.
3. **Patience**. The unique candidates B, C, D map to positions 4, 2, 5.
   The increasing subsequences 4, 5 and 2, 5 tie. Git's
   [xpatience.c](https://github.com/git/git/blob/v2.54.0/xdiff/xpatience.c)
   keeps the smaller tail, 2. It extends C with D, grows equal edges and
   recurses in the gaps. Shared regions without unique matches fall back
   to the classic algorithm.
4. **Histogram**. Git's
   [xhistogram.c](https://github.com/git/git/blob/v2.54.0/xdiff/xhistogram.c)
   indexes old-side frequencies, scans the new side and extends eligible
   matches in both directions. Here B extends backward into AB. Its rarest
   line ties C in frequency and the longer block wins. The remaining
   right-hand region yields D.
5. **devtools.nvim**. Its Histogram adds both sides' counts and takes
   the first minimum on the old side. Moving log() below three other
   distinct calls locks that first line in place. The subsequent word
   comparison runs separately on either side. Reversing the inputs
   instead locks the three calls in place. The final statistics compare
   line matches for a fixed original against all 24 permutations of
   those four calls. They do not estimate how often this happens in code.

The probes can be inspected from this directory with
`../../.venv/bin/python diff_lesson.py algorithms | jq .lua`.

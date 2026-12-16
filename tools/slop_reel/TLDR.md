# Slop Reel editing experiments

Before making a first cut, read the private editing notes when available
at `SUFFICIENT_EDITS.md` (ask wes where it lives).
Record confirmed decisions, examples and rationale there. Keep course
details and review material out of this repository.

- **Separate what to keep from where to cut.** On this A/B test, all five
  models found the definition and retake with a minimal prompt. All five also
  picked WhisperX's 16.20s word endpoint, which clipped the tail of “noise.”
  A separate boundary review caught it.
- **Give the agent a transcript and a waveform on one clock.** Normalize
  sources to a shared zero start. Draw peaks from native-rate audio in 2 ms
  buckets so quiet consonant tails survive. WhisperX brackets are approximate
  anchors. On this specific splice, Gemma E4B's audio-only judgment was unreliable.
  Keep video frames available for visual continuity when it matters.
- **Verify the render.** Inspect both sides of each proposed join, render the
  edit, then verify the rendered transcript and waveform. Use an independent
  reviewer when a boundary is ambiguous. Tune pause length to the transition
  and the visuals. A quarter-second test target is an editing choice.

## Two editing operations

**Ordinary cut · implemented.** Join complete excerpts at quiet boundaries.
The render tool rejects a boundary with sustained waveform activity on both
sides and suggests an outward quiet candidate that keeps more of the original
excerpt. The agent can inspect the suggestion, revise the list, and verify the
new render.

**Mid-wave splice · future tool.** Deliberately join the start of one take to
the finish of another inside active speech to repair a flub. Review the exact
splice for intelligibility, audible discontinuity, and visible continuity.
Keep this operation separate from the basic editing agent's ordinary cut tool.

See [EVALS.md](EVALS.md) for repeatable runs and the
[trace format](../TRACE_FORMAT.md) for reviewing model messages and images.

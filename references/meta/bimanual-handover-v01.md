# Accepted AC append log


## Accepted AC: x5-f02338a11df7c5a1b5db727ddf211b87c9cbea57fe7d507672f115f79cd116b3

### Original task goal

Start with the transfer object on the table. Require shared contact during transfer and a stable receiving-hand hold at least 30 mm above the tabletop. This derived clearance tests unsupported transfer at the X5 station. Lead with the right arm.

Source task: x5-f02338a11df7c5a1b5db727ddf211b87c9cbea57fe7d507672f115f79cd116b3

Selected round: 1

Claim scope: Observed benefits in the listed categories on this task only; learning_behavior does not establish outcome, cost or transfer gains.

### Strategic

1. **Separate requirements from choices.** Read the public goal, robot state and scene. For an airborne two-arm transfer, distinguish required ownership/support changes from your chosen grasp region, rendezvous and carry orientation. Reuse working sensing and motion capabilities, but obtain local geometry anew.
2. **Make a provisional executable plan.** Check rough pickup and receiving/hold feasibility, not every possible configuration. Investigate surprising interface failures before enlarging searches. Preserve accepted planning results rather than silently re-solving them. Once a plausible attempt is supported, execute; endpoint IK alone does not establish contact or retention.
3. **Learn at consequential transitions.** Use the first required lift or transport to test object motion and visibility. Continue when evidence supports retention, updating receiver geometry from the observed object. Repair or retry capture when it does not. Add a targeted trial only when its possible outcomes change the next action.
4. **Revisit optional commitments, then validate.** When the same carry or rendezvous repeatedly blocks progress, compare alternative interaction regions or locations and their receiver approach/hold feasibility while preserving working components. Do not demand complete causal identification before trying a viable alternative. Validate the complete task across required variation; normal return or a visual proxy is not task success. Stop exploring when validation establishes the required reliability.

### Tactical

### Tactical 1

**Same-state interface control**
- **When to use:** A planning search fails broadly, implausibly quickly, or after changing request construction.
- **Method:** Use a measured current pose as a positive control. Hold pose and robot state fixed while varying only the suspect representation or optional argument; inspect returned errors.
- **Possible outcomes → next decisions:** One form succeeds and another fails: repair request construction. Controls succeed but candidate targets fail: investigate geometry or solver dependence, not format. Controls also fail: retain uncertainty and consult another public example or result; do not declare the workspace unreachable.
- **When to skip / opportunity cost:** Skip unchanged, already-demonstrated calls. This displaces candidate-pose search or immediate execution.

### Tactical 2

**Distinguish lost tracking from lost capture**
- **When to use:** A required motion completes but object tracking disappears or disagrees with predicted retention.
- **Method:** Inspect before/after RGB-D and measured tool motion. Compare identifiable object parts, not only a changing visible-surface centroid; use another available view if needed.
- **Possible outcomes → next decisions:** The object visibly follows the tool despite detector failure: repair tracking and update its observed relation to the tool. It remains on support or visibly slips away: repair capture or motion before receiver alignment. Occlusion or uncertain correspondence: keep retention unresolved; choose another view or useful recovery without claiming confirmation.
- **When to skip / opportunity cost:** Skip decisive existing evidence; extra observation delays continuing the handoff or retrying capture.

### Provenance

~~~json
{
  "candidate": {
    "path": "/runs/dual-x5/formal48-11/original/branches/x5-f02338a11df7c5a1b5db727ddf211b87c9cbea57fe7d507672f115f79cd116b3/round-01/ac/candidate.json",
    "sha256": "e6e7f12e58c9de6509971b1fa5706f9c6e13112b4d03acd9aaf3500cc93d9ca3"
  },
  "family_ref": {
    "path": "/runs/dual-x5/formal48-11/original/branches/x5-f02338a11df7c5a1b5db727ddf211b87c9cbea57fe7d507672f115f79cd116b3/round-01/family.json",
    "sha256": "b056716b3177ea2f7f3a0c97f7ffa8225b1267f4efc1efd3ce450b118aad2460"
  },
  "verdict": {
    "path": "/runs/dual-x5/formal48-11/original/branches/x5-f02338a11df7c5a1b5db727ddf211b87c9cbea57fe7d507672f115f79cd116b3/round-01/verdict.json",
    "sha256": "3588f3f117f00419a433598e39a4a4a8e27c5f8581e612ef964cf4f7f53e5336"
  }
}
~~~

Appended verbatim; conflicts and cross-task transfer are not evaluated.

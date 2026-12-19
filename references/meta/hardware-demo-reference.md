# Meta: learning and executing an unfamiliar manipulation task

Part I is read, in order, when you receive the task instruction and its scene, and it stays in force afterwards: it is the plan and strategy that every later exploration and every execution attempt must consult and follow. Return to it before each new attempt and whenever a result surprises you, and check your next step against it. Part II is a library: open an entry when its trigger appears in your own run.

## Part I — Strategy

### 1. The roadmap

1. **Fix the completion contract.** From the task text, write down what must be true at the end (final object relations, held or released, clearances), what must hold throughout (forbidden contacts or motions, ordering, which arm or tool leads), and the observation that will decide each clause. Keep required effects on objects separate from poses your own program chooses. Every later check is derived from this list; a clause not written down here goes unverified. Done when each clause has an observable test.

2. **Ground only what would change the first attempt.** Establish which entity is which, the reference frames in play, the surface you will touch, and the destination or support geometry, using observations already available and capabilities that already work. Check every proposed target (mask, grasp candidate, receptacle estimate, IK solution) against raw image or depth in one common frame. A successful call, a confidence score or a reachable pose is not evidence of usable geometry, and an empty proposal set is not evidence of infeasibility: build an observation-derived alternative. Stop as soon as a plausible whole attempt exists. Typical failure: a mask that covers only part of the object, the support, or the wrong entity, trusted because it ranked first.

3. **Make the first full attempt the main experiment.** Before relying on any request form, option or tolerance you have not seen accepted, exercise it once on a measured current pose. Begin from documented defaults and tighten acceptance only where a task margin you can state demands it; unsupported precision halts the run before the stage you wanted to test. Then run end to end, having decided in advance what each transition will reveal (arrival, closure, object motion during the first required lift, release, final state). Add a separate probe only if its possible answers would lead to different next attempts.

4. **Locate the earliest stage actually reached, and what proves it.** Read the official task outcome first: terminal success can interrupt a motion that reports failure. Then walk the chain (request accepted, plan found, trajectory executed, endpoint verified, contact made, object following the hand through the required lift and carry, final relation, release and settling) and mark the last link that has positive evidence. Judge retention by the object's own displacement relative to the hand, never by jaw aperture, a tracker, or a closure flag. Links never reached are untested, not failed. Use existing traces and images before commissioning new motion. Done when you can name the first unsupported link and the evidence for it.

5. **Repair only that link, at the layer the evidence implicates, then rerun.** Decide whether the break lies in the request form, the planner's target or state, execution tracking, endpoint verification, contact geometry or retention, and change only that layer. A rejected request licenses no physical conclusion, and a residual is judged against what the next action physically requires, not against a default or a number from elsewhere. Keep every supported component. If your own action moved something that later targets depend on, observe again before recomputing them. Rerun at once so the previously blocked stages become observable, rather than perfecting the repair in isolation.

6. **Accept success only on the final object state, across the whole required variation, and keep the best executed program.** Command success, accurate hand placement and a carried object do not establish the required end state. When a comparison or ablation is required, aim it at one consequential whole choice that earlier runs have not isolated; keep the simpler variant only if reliability survives, and let observed outcomes overturn your beliefs about what was necessary. Do not repair a variant you weakened on purpose. Select a program that was actually executed, and stop investigating once no remaining answer could change the selection.

Situational steps, to weigh after seeing your own task:

7. **When the task puts more than one end effector, or more than one moving part, on the same object,** screen the paired endpoints under the states they will actually have (object already moved by the first contact, both tools at full extent), establish retention for each contact separately, and, if the same carry or rendezvous keeps blocking progress, compare alternative contact regions or meeting locations rather than retuning the one that fails.

8. **When a failed attempt could leave the scene somewhere you cannot restore** (object out of reach, a receptacle or support displaced, material deformed), order your attempts so the first is the one whose failure is most informative and cheapest to undo, and re-observe before the next.

### 2. Common pitfalls

Each item: what it looks like in your run, then what to do.

- **Reading a stopped motion as a failed task, or a rejected endpoint as a missed target.** A failure flag or timeout appears on a call and nothing after it runs. Read the official task outcome first, since terminal success can interrupt a motion. Then separate planning, trajectory execution and final verification, and compare requested with measured pose against what the next action physically needs. Completed execution, a small residual and adequate margin point at the acceptance rule. Failed planning, a large residual or visible displacement point at target, route or tracking. Do not loosen acceptance until the second reading is excluded, and never import a tolerance from another run.

- **Treating a rejected request as an unreachable workspace.** Every candidate fails, failures return implausibly fast, or a pose that worked earlier now fails. Read the full typed error. Replay the intended request form on a measured current pose as a positive control, then change one factor at a time (argument, pose representation, robot state, how much of the task has already run). Only an accepted request that fails on the candidate says anything about geometry. If the controls also fail, leave feasibility unresolved and consult a working call. Reuse accepted solutions only while their state assumptions still hold.

- **Trusting a proposal because it was returned.** A mask lands on the support, a neighbouring object, or one component of a container. A top-ranked grasp offers no material the fingers can engage. Outline extrema stand in for required contact features. A target and a release guard come from the same mask and are counted as independent confirmation. Overlay the selected pixels or projected contacts on the raw image, check that they cover the boundary that matters, and recompute every dependent target and guard after repairing the representation.

- **Counting closure as capture.** Jaw aperture, a closure status, a tracker that follows or loses the object, and the centroid of a changing visible surface each disagree with reality at times. The evidence is the object's own displacement relative to the hand through the lift the task requires, compared on identifiable parts before and after. If views are occluded, keep retention unresolved and let the next required motion supply the answer.

- **Blaming a stage that was never reached.** The run stops before contact, a guard aborts before release, or a request fails before transport, and the repair is aimed at grasp or placement anyway. Name the last link with positive evidence and aim the repair at the link after it.

- **Stale geometry after you disturbed the scene.** A push, approach or closure moved a receptacle, support, or part of a deformable object, and later targets still come from the first look. Re-observe after any contact that could have moved something, then recompute.

- **Placement failing while manipulation works.** The target comes from partial depth and measures the aggregate rather than the boundary or support feature the goal refers to, so release lands inside by estimate and outside in fact. Contrast the aggregate with a feature-based estimate on data you already have, and inspect the achieved object state at release before touching the motion.

- **Repeating a correction that is not converging.** The same target is re-commanded while the residual stays flat or grows, or few ticks actually ran (a large step cap is not sustained control). Let measured improvement govern continuation, not a repeat count. When it stalls, stop identical repeats and change the target, path or approach.

- **Adjusting precision by reflex.** Acceptance tighter than the documented default, with no task margin you can name, ends the run before the stage you wanted to test. Acceptance loosened without checking the physical margin lets a real miss through. Tie every acceptance change to a margin read off your own scene.

- **Fixing the latest failure and breaking the rest.** A repair is validated only on the layout that failed, case-specific patches pile up, or one layout gains while another regresses. Compare per-layout results against the best executed program, and when a fix helps one case and hurts others, reopen the explanation instead of adding another patch.

- **Diagnostic sprawl.** Replays, extra views and dedicated trials answer questions whose answer would not change the next action. A viewing move also changes the robot's configuration and can disturb what follows. Before any probe, write down two possible answers and the different next actions they would trigger; if they trigger the same action, execute instead.

- **Misreading a comparison or ablation.** The deliberately weakened variant gets repaired to explain it, equal success counts are taken as equal tolerance, or a mechanism is credited because a predicted failure did or did not occur. Report what the outcomes show at the stage actually reached, and revise necessity beliefs when predicted harm is absent.

- **Coupled contacts handled one at a time.** One hand's contact displaces the material the other will use, one grasped region follows while the other stays, the object tilts or is lost in joint transport despite clean tracking, or tools meet near contact because open fingers were left out of the clearance check. Observe each contact separately, count the whole tool including open fingers, and compare requested with measured tool motion alongside synchronized views of both tools.

## Part II — Tactics

### 3. Tactical library

#### A. What did a stopped or failing motion actually do?

**A1. Triage a motion that reports failure or stops the run**
- **When to use:** A motion call returns failure, timeout or termination before the stage you wanted to evaluate, and the choice between repair, retry and redesign is open.
- **Method:** Read the official task outcome first. Then take the earliest rejected call and separate its planning result, trajectory-execution result, endpoint-verification result and typed error. Compare requested with measured pose in one frame, and look at a nearby image for contact, obstruction or displaced objects.
- **Possible outcomes → next decisions:** Task already succeeded → keep the behaviour; do not repair the interrupted motion. Trajectory completed, only verification failed, and the error fits the next action's margin → change the acceptance rule alone (A4). Planning failed, residual is large, or an object visibly moved → investigate target, frame, route or tracking before touching acceptance. Inconclusive → retain uncertainty; fetch one decision-relevant view or trace, or return to a bounded whole attempt without naming a cause.
- **When to skip / opportunity cost:** Skip when recorded evidence already names the failed link. Extra diagnostic motion displaces the repaired whole-task attempt; use recorded calls and images first.

**A2. Bounded same-target continuation**
- **When to use:** A motion on an apparently clear approach ended near a feasible target and missed the requested accuracy; whether to continue or redesign is unresolved.
- **Method:** Reuse existing same-target traces. Otherwise re-command the unchanged target at the original acceptance and compare the residual before and after, counting ticks that actually executed (a large step cap is not sustained control). Let measured improvement, not a repeat count, set a finite allowance.
- **Possible outcomes → next decisions:** Residual contracts → keep bounded settling as a recovery, resume the task, and reuse it for comparable failures. Flat or worsening residual, or few ticks executed → stop identical repeats and investigate route, frame, contact or approach. Persistent substantial residual → compare planned with measured joints or try another feasible approach, without declaring the target infeasible. Ambiguous → one more state or view, or a different supported attempt.
- **When to skip / opportunity cost:** Skip when traces already answer, geometry is visibly wrong, contact is the likely limit, or the task is already reliably solved. Costs a fresh approach or a contact test.

**A3. Judge a residual against what the next action needs**
- **When to use:** An endpoint shows position or orientation error, or an auxiliary criterion (joint-level convergence, closure settling) fails while the pose looks close.
- **Method:** Compare position and orientation separately, in the same frame, against what the next action requires (alignment, clearance, engagement depth, aperture around the object). Use earlier states and joint progression: worsening translation does not mean stalled rotation. Do not import a fixed threshold.
- **Possible outcomes → next decisions:** Pose meets the requirement but an auxiliary joint criterion fails → revise that criterion from measured convergence and revalidate, keeping the task-space requirements. Pose outside the requirement despite successful planning → correct execution before changing grasp geometry. Frames or measurements ambiguous → take a fresh state or view. A timeout, or a small position residual alone, does not grant permission to proceed.
- **When to skip / opportunity cost:** Skip when positioning is already verified or the failure arose only after contact. Readback and correction delay the actual grasp attempt.

**A4. Acceptance-only repair after a verification-only rejection**
- **When to use:** Planning and trajectory execution completed, only endpoint verification rejected, and observed alignment supports the required margin.
- **Method:** Keep target geometry and the task-success criterion. Move acceptance only to a setting the controller has demonstrably attained, and test it through the next physical action rather than a standalone probe. Tightening verification does not improve actuation.
- **Possible outcomes → next decisions:** The next action proceeds → keep the setting and validate across layouts. The next action fails because the pose was in fact inadequate → return to continuation (A2) or target repair. Unclear → leave acceptance as it was and use the bounded continuation.
- **When to skip / opportunity cost:** Skip when the failure is planning or physical misalignment; loosening verification does not address either. The trial displaces correction work.

#### B. Did the object come along with the hand?

**B1. Decide possession with the lift the task already requires**
- **When to use:** Pickup is uncertain, closure status, aperture and imagery disagree, or a contact command reports failure while a usable grasp still looks plausible, and carrying is required.
- **Method:** From existing observations take views before closure, after closure and after the lift. Identify the same object by its parts rather than by a detector label, and compare its displacement with the hand's measured motion in one frame. Treat aperture and closure status as corroboration only. If the lift has not run yet and contact is plausible, let the next required separating motion be the test.
- **Possible outcomes → next decisions:** The object follows and stays → continue downstream and keep the closure behaviour for that contact regime. It stays on its support, slips, or is visibly blocked → repair acquisition (contact target, approach, closure) before touching transport or destination. Retained at first but lost during the lift → investigate retention under that motion. Occluded or equivocal → keep possession unresolved; use another available view, or run the next step as an explicitly unconfirmed test.
- **When to skip / opportunity cost:** Skip when retention is already shown under comparable conditions or contact was never reached. A dedicated disturbance delays transport or a regrasp; prefer evidence from the required action.

**B2. Slow closure versus failed capture**
- **When to use:** A closure times out with plausible partial contact, or an abrupt closure loses an object that the jaws appeared to overlap.
- **Method:** Compare commanded with measured opening, imagery, wrist-view overlap between jaws and object, and any closures that worked. If settling is plausible, try one bounded continuation or an incremental closure without changing geometry, and judge the result during the next ordinary task motion.
- **Possible outcomes → next decisions:** Completion followed by visible retention → preserve the grasp and continue. Empty jaws with the object left on its support or escaping → repair the grasp, using the overlap evidence to choose between contact geometry and closure behaviour. Visible miss, slip or continued closure failure → investigate capture alternatives. Opening lag with no visible carry, or occlusion → unresolved; seek a useful view or stop that branch without declaring a grasp.
- **When to skip / opportunity cost:** Skip when capture is verified or visibly missed. Extra closure trials delay transfer or a regrasp.

**B3. Lost tracking versus lost capture**
- **When to use:** A required motion completes but object tracking disappears or disagrees with the predicted retention.
- **Method:** Inspect before and after RGB-D together with measured tool motion. Compare identifiable object parts, not the centroid of a changing visible surface; use another available view if needed.
- **Possible outcomes → next decisions:** The object visibly follows the tool despite detector failure → repair tracking and update the object's observed relation to the tool. It remains on its support or visibly slips away → repair capture or motion before any receiver alignment. Occlusion or uncertain correspondence → keep retention unresolved and choose another view or a useful recovery without claiming confirmation.
- **When to skip / opportunity cost:** Skip when existing evidence is decisive. Extra observation delays continuing the transfer or retrying capture.

**B4. Locate the moment the object stops coming along**
- **When to use:** A grasp looks plausible, the object is absent later, and a geometry or closure change is being considered.
- **Method:** Align existing wrist and scene views with closure, lift, carry and release, together with commanded and measured jaw opening. Track the object relative to the fingers and to its support, and compare a failed case with a retained one. Check that the segmentation covers the contact surfaces; confidence alone does not show that. Use the next ordinary pick to test the revised hypothesis.
- **Possible outcomes → next decisions:** Displacement during approach or closure → revise contact target, approach or closure. Retained after the lift but lost in carrying → investigate the carrying motion. Retained until release → investigate placement geometry. Occlusion or poor depth → leave the diagnosis open; use another view or a bounded repair without claiming confirmation.
- **When to skip / opportunity cost:** Skip when evidence already localizes the break or a returned planning error prevented contact. Added sensing delays a repaired whole-task attempt.

**B5. Resolve acquisition before interpreting a downstream relation**
- **When to use:** A changed grasp, mixed lift outcomes, or an unsuccessful mating or placement makes the assumed part-to-hand relation decision-relevant.
- **Method:** Compare an identifiable surface's displacement and direction with its initial support and the measured hand pose. Examine a failed-looking case as well as a promising one. Prefer a coherent surface patch; pooled colour bounds or a single slope do not establish attachment. Never feed the cloud of a visibly unheld part into held-part alignment. Use another calibrated view only if it can separate the alternatives.
- **Possible outcomes → next decisions:** The part follows its hand with a consistent pose → continue with that measured relation. It stays behind, separates, or changes orientation relative to the hand → repair acquisition or the grasp transform before refining the downstream step. Inconclusive correspondence or visibility → use another useful view, a bounded continuation, or ordinary execution without claiming retention.
- **When to skip / opportunity cost:** Skip when comparable motion already supports the relation. Extra views or replays delay a grasp retry or a complete attempt.

#### C. Is the geometry I am acting on what I think it is?

**C1. Qualify a grasp pipeline on its real input**
- **When to use:** A new or changed segmentation-to-grasp path is about to support an attempt, or a provider returned no candidate or a suspect one.
- **Method:** Check the intended mask against raw RGB and public 3-D geometry; annotation colours and ranking alone do not identify an object. Run the program's own generator and selector on that mask. Inspect any selected pose's frame and reachability without treating IK as contact evidence.
- **Possible outcomes → next decisions:** No selected candidate, or a clearly wrong mask → repair selection or build an observation-supported alternative before any sweep. A plausible candidate → attempt the task, and use visible object motion and retention (gripper state only as corroboration) to decide whether placement was meaningfully tested. Ambiguous identity, pose semantics or visibility → retain uncertainty; obtain a discriminating view or a bounded pickup trial instead of declaring success or regenerating candidates indefinitely.
- **When to skip / opportunity cost:** Skip when this pipeline already shows retention under comparable variation. Extra queries or a separate probe delay a complete attempt or a repair retry.

**C2. Check what the detector selected**
- **When to use:** A fallback detector supplies manipulation targets, object names are visually uninformative, or localization is trusted mainly because its bounds repeat.
- **Method:** Draw the selected pixels or projected contact locations on the original image and compare them with the object's visible boundary and the requested features (corners, handles, rim). Use local depth where it resolves ambiguity. When names say nothing, compare candidate masks and source-destination relations; confidence is not identity.
- **Possible outcomes → next decisions:** Selection matches the object and features → proceed. It covers the support, another object or the wrong features → revise localization or targeting before extending its motion plan. Several candidates stay plausible, or boundaries are ambiguous → seek a discriminating view or query, or run a provisional attempt that can tell them apart.
- **When to skip / opportunity cost:** Skip when correspondence is already supported. The check delays a reachability trial or a direct retry.

**C3. Does the destination estimate cover the usable opening?**
- **When to use:** A container or support localization may cover only a component, or several decisions (target, release guard, recovery) hang on one destination estimate of uncertain coverage.
- **Method:** Compare the selected mask or cloud and the intended target with the visible opening in current RGB/depth. Inspect other available candidates for relevant surfaces the selection omits, and check spatial association before using them; confidence and a whole-object box do not establish coverage, and merging is not automatically appropriate. A target and a guard derived from the same mask are not independent confirmation.
- **Possible outcomes → next decisions:** An associated candidate supplies missing structure → repair or requery the representation and recompute every dependent target and guard; do not just widen tolerances. The estimate agrees with the visible opening → keep it and use the next execution to examine loaded motion and retention. Occlusion, calibration doubt or conflicting candidates → one better view if it changes the immediate decision, else execute without claiming validation.
- **When to skip / opportunity cost:** Skip when recent applicable evidence supports the geometry or another bottleneck dominates. Do not repeat inconclusive checks indefinitely.

**C4. Check what the target estimate actually measures**
- **When to use:** Manipulation completes but placement fails, the target comes from partial image/depth geometry, or the receiver may have been displaced by the interaction.
- **Method:** Compare image support and spatial coverage with the boundary or support feature the goal refers to, and contrast an aggregate estimate (centroid, box) with a feature-based one using existing data first. Compare the receiver before and after the interaction, and the object state at release.
- **Possible outcomes → next decisions:** Supported disagreement → test a feature-based estimator while keeping the working manipulation. Agreement → keep the estimator provisionally and examine achieved object state or release. Receiver visibly moved → repair the path or refresh the geometry rather than reuse the stale target. Sparse or contaminated evidence → one alternative view, or resume the best execution. A repair that fixes one case but breaks others → reopen the explanation instead of stacking case-specific patches.
- **When to skip / opportunity cost:** Skip when evidence implicates a different failing link. Another view moves the robot and can alter the following approach.

**C5. Check the contact reference**
- **When to use:** A contact rule assumes an undocumented tool offset, a full shape inferred from partial depth, or a part's centre as the grasp point; or verified motion still fails to establish enclosure.
- **Method:** Reuse calibrated views and the achieved pose, preferably at a checkpoint the task already requires. Compare visible fingers, object surfaces and support; confirm the mask selects the intended region; include residual pose error. Ask whether the proposed contact offers material the jaws can actually engage.
- **Possible outcomes → next decisions:** A contradicted spatial assumption → revise that reference and keep the supported motion. Consistent evidence → keep it and test the required manipulation. Occlusion, wrong masks or conflicting views → retain uncertainty; get a discriminating view or return to an executable hypothesis without claiming calibration.
- **When to skip / opportunity cost:** Skip when contact relations are already supported. A separate diagnostic can delay the required lift or a useful retry.

**C6. Ground a tool-to-contact offset before pushing**
- **When to use:** A push or sweep plan depends on an unverified offset between the end-effector reference and the surface that will touch the object, or on a changed gripper configuration.
- **Method:** At an already-reached clear pose, preferably in a supported orientation, register calibrated tool depth to the measured pose. Isolate the candidate surface geometrically, since a semantic mask can include unrelated objects, and compare it with the assumed contact line.
- **Possible outcomes → next decisions:** A separable surface agrees → keep the geometry and execute. A measured displacement → adjust the tool-frame targets and test. Occluded, mixed or missing points → make no calibration claim; use another informative view or a supported alternative.
- **When to skip / opportunity cost:** Skip when the same contact geometry already works. Calibration delays an ordinary attempt and an extra orientation change can create a reachability problem.

#### D. What did a failed planning or request call actually test?

**D1. Same-state interface control**
- **When to use:** A planning search fails broadly, implausibly quickly, or right after the way the request is built was changed; or a proposed repair depends on an optional argument you have not yet seen accepted.
- **Method:** Read the complete typed error first. Then use a measured current pose as a positive control: hold pose and robot state fixed and vary only the suspect representation or optional argument, one factor at a time, before enlarging any search. Use a non-motion query when one exists.
- **Possible outcomes → next decisions:** One form succeeds and another fails → repair request construction; no physical feasibility conclusion follows. Controls succeed but candidate targets fail → investigate geometry or solver dependence with a focused pose search, not a format change. Controls also fail, or results are ambiguous → keep the uncertainty, consult another public example or use an operation already demonstrated; do not declare the workspace unreachable.
- **When to skip / opportunity cost:** Skip when equivalent calls are already demonstrated or the error already states its cause. The check displaces candidate-pose search or the next physical attempt.

**D2. Trace a failure to the call that actually stopped the run**
- **When to use:** A useful attempt stops before the manipulation you meant to evaluate, an operation fails although a similar query succeeded, or a failure would otherwise trigger a wider orientation, position or route search.
- **Method:** Find the first failed public call. Compare its exact inputs (arm, frame, pose, optional parameters, representation, assumed initial state) and its typed response with a call that worked; reuse existing traces before issuing another query. If execution context seems relevant, compare the same target in contexts already reached through useful execution. Distinguish a boolean pre-check that solved from a later execution that solves again after the state has changed.
- **Possible outcomes → next decisions:** Explicit capability, argument or initialization rejection → make a minimal interface repair and keep the physical hypothesis. Target solves before motion but fails afterward → try reusing precomputed joint solutions while their geometry and state assumptions hold, and treat cached plans as hypotheses until executed. Accepted comparable calls with differing feasibility → investigate pose or state dependence (D3). Generic or conflicting errors → leave geometry versus solver context unresolved; choose one discriminating query or another executable approach.
- **When to skip / opportunity cost:** Skip when the cause is already established or a physical blocker explains the stop. Extra planning comparisons delay contact trials or a repaired whole-task attempt.

**D3. State-dependent feasibility contrast**
- **When to use:** A pose that was accepted earlier now fails, or one aggregate planning failure hides which arm or endpoint is the limiting one.
- **Method:** Reuse matching calls first. Otherwise compare the same arm, frame, pose and invocation before and after the part of the task that changed the state, and read the typed error for each arm and endpoint separately. Test the exact limiting poses, including orientation, rather than nearby examples.
- **Possible outcomes → next decisions:** Accepted before and rejected after → state-sensitive planning: reconsider the approach, plan at a state where the query succeeds, or reuse a validated solution only while its assumptions hold. Consistent rejection → investigate target or orientation feasibility, not grasp mechanics. Unsupported calls or unmatched conditions → correct the comparison or return to execution without declaring the target unreachable.
- **When to skip / opportunity cost:** Skip when the contrast is already supported. A replay displaces the next complete attempt; prefer the next necessary retry.

#### E. Did my own path, contact or release change the scene?

**E1. Near-contact path versus target**
- **When to use:** A near-contact move fails, or visibly disturbs the object or the receiver before the intended closure or release, although the target itself still looks plausible.
- **Method:** Compare requested with actual poses and before/after images, including successful attempts when available. If long joint-space interpolation is implicated, use the next task attempt to test shorter task-space waypoint moves with the same endpoint and orientation, keeping the behaviour that follows unchanged. Derive the path from current geometry. Inspect the object pose and the stage reached, not the motion boolean.
- **Possible outcomes → next decisions:** Stable approach and preserved object pose → keep the path repair provisionally and test downstream completion. Persistent trouble near the same endpoint → reconsider target geometry, reachability or terminal contact instead of subdividing further. Earlier failure, occlusion or mixed changes → inconclusive; consult another existing view or return to a justified retry without naming a mechanism.
- **When to skip / opportunity cost:** Skip when no near-contact discrepancy exists or an existing contrast already answers it. A separate trial displaces a full-task retry, and subdivision adds control steps of its own.

**E2. Separate unfinished motion from changed task state**
- **When to use:** A failed manipulation leaves you choosing between continuing toward the same goal and changing the plan.
- **Method:** Inspect existing action results, the requested target, joint and pose errors and the direction of motion. Compare before/after views when movement of the object or receptacle could invalidate continuing. Start from one representative failure, not every trace.
- **Possible outcomes → next decisions:** A feasible plan, continued progress and preserved object relations → a bounded fresh same-goal retry with supported geometry unchanged. Visible displacement of the object or receptacle that breaks the intended relation → repair the implicated path or refresh the affected geometry; extending the motion does not help. Inconclusive → take another state sample or a clearer view only if it would choose between these, otherwise return to a supported alternative.
- **When to skip / opportunity cost:** Reuse a recovery already supported under matching conditions. Inspection or a diagnostic interaction displaces the next attempt or the validation of a repair; do not make it a check at every movement.

**E3. Residuals before retries at contact**
- **When to use:** A pose command fails near its target during a contact-bearing motion (push, sweep, press, approach into a narrow gap) and the task is unfinished.
- **Method:** Reuse trace and pose evidence. Compare requested with measured pose, the ticks that actually ran, and whether contact occurred. If needed, run a bounded same-target continuation.
- **Possible outcomes → next decisions:** Error shrinking in free space with added ticks → allow settling and keep the geometry. Persistent error at contact with visible deflection → reconsider contact height or surface instead of extending retries. Ambiguous trend or contact → inspect another view or test a different supported approach.
- **When to skip / opportunity cost:** Skip if planning failed or existing evidence already settles it. Extra retries delay a revised contact attempt.

**E4. Determine whether the intended downstream test happened**
- **When to use:** A motion timeout or a program guard prevents a planned release or other downstream action, or the program aborted ahead of the stage you meant to evaluate.
- **Method:** Inspect the actual call order, the measured tool and object state, and images against the observable prerequisites of that next action, not the controller's success flag. Separate demonstrated physical failures from the program's own decision to abort.
- **Possible outcomes → next decisions:** The action was skipped but its prerequisites were supported → test a narrowly conditional continuation and judge its actual result. State visibly displaced or prerequisites violated → repair the approach or reuse a demonstrated alternative, and leave the downstream hypothesis untested. State ambiguous → keep that uncertainty; obtain a discriminating view or return to supported execution.
- **When to skip / opportunity cost:** Skip when the action clearly occurred and the failure lies elsewhere. The diagnosis displaces an immediate retry; use it when continuing versus repairing the approach is undecided.

**E5. Resolve a disputed grasp–carry–place boundary**
- **When to use:** Motion status conflicts with apparent progress, or changed geometry or motion may have invalidated a previously supported grasp–carry–place transition.
- **Method:** Compare existing views or public localization at the last supported hold and at the next boundary, together with measured pose and motion details. Check retention, the object's configuration and its clearance for the next action. Endpoint proximity and gripper opening alone are insufficient.
- **Possible outcomes → next decisions:** A retained, suitably configured object → keep the targets: continue if ready, or test a bounded same-target correction if the residual still matters, keeping the acceptance criteria. Visible loss or unsuitable arrival → repair grasp or carry. Supported arrival followed by unsuccessful placement → look downstream. Occluded or ambiguous views → retain uncertainty and choose another discriminating view or a task-advancing retry without declaring readiness.
- **When to skip / opportunity cost:** Skip when existing evidence already selects the next action. Extra views or trials delay direct continuation or a complete retry; do not require checks at every successful boundary.

#### F. What changes when two hands, or a deformable or multi-part object, are involved?

**F1. Engagement failure versus transport failure**
- **When to use:** A multi-contact attempt (one gripper per region, per handle or per corner) reaches closure and later motion, but the material's response or an unsuccessful final result needs interpreting.
- **Method:** First inspect existing observations around closure and around the first informative carry motion. Compare each gripper's measured movement with its intended region, and with the edge or part that was meant to stay put, using images or depth. Jaw width and the maximum height of the object are supporting signals, not proof that every contact holds. If visibility is inadequate, choose one useful alternate view or a brief task-advancing movement.
- **Possible outcomes → next decisions:** One or both regions fail to follow their grippers → investigate contact localization, approach direction or retention before tuning final placement. Both follow, but the intended stationary edge moves or alignment deteriorates → investigate transport geometry using the observed span of the material. Both follow and the edge relationship stays suitable → continue toward alignment and release. Occlusion or conflicting signals → retain uncertainty; use another existing view, or continue to a more informative task transition.
- **When to skip / opportunity cost:** Skip when an earlier planning failure prevented contact or existing evidence already resolves engagement. Extra observation or movement delays a repair or a completion attempt; avoid a separate grasp experiment when ordinary execution already supplies the evidence.

**F2. Use the first movement to assess each contact**
- **When to use:** Closure and subsequent tool movement occurred, retention of a deformable or multi-part object is uncertain, and finishing the transport is not needed to learn it. A blocked transport does not prevent examining what happened during closure and lift.
- **Method:** Inspect existing views before closure and during the next useful lift or transport. Compare each intended region with the gripper meant to hold it. A checkpoint name, a closed jaw or a global height alone does not answer the question for each region.
- **Possible outcomes → next decisions:** Every region visibly follows → continue and assess later alignment or loss. A region remains behind or separates → revise that target or contact before any placement tuning. Occlusion or ambiguous deformation → retain uncertainty, consult another view, or continue to a more informative segment.
- **When to skip / opportunity cost:** Skip extra observation when existing evidence resolves contact. A separate test delays the fold or move, a regrasp, or another retry.

**F3. Separate tracking error from tool clearance**
- **When to use:** A two-arm approach fails near apparent contact although the endpoint targets look plausible.
- **Method:** Review the existing segment before the failure. Compare requested with measured tool-point motion, alongside synchronized views of both complete tools, open fingers included.
- **Possible outcomes → next decisions:** Motion leaves the intended route before contact → repair path generation or execution tracking. Motion tracks the route but the tools visibly meet → revise clearance, orientation or timing between the arms. Occlusion or sparse samples → keep both explanations open; use another view or a worthwhile targeted retry.
- **When to skip / opportunity cost:** Skip before any executable motion exists, or once clearance is resolved. Further investigation displaces retention work or another complete attempt.

**F4. Did an earlier contact displace a later target, or is transport losing the object?**
- **When to use:** In coordinated manipulation, the first contact may have moved the material a later contact depends on, or completed transport loses the object although the robot motion succeeded.
- **Method:** Compare corresponding visible material and the grippers before and after the relevant contact, then around the onset of transport, starting from existing RGB/depth and robot-state evidence. If that is insufficient, obtain the missing observation during an applicable execution that already reaches this stage, keeping its contact and motion choices unchanged for the measurement. Account for occlusion and for visible surfaces that change as the object moves, which can invalidate height comparisons.
- **Possible outcomes → next decisions:** Displacement larger than the observation uncertainty that breaks the planned contact → update that target and revalidate the affected route. Target still consistent, but the material visibly separates during transport → investigate engagement or transport while keeping the supported localization. Missing correspondence, blocked execution, or an object raised without clear contact evidence → retain uncertainty; choose another useful view or resume an evidence-supported attempt without claiming retention, or its failure mechanism, is established.
- **When to skip / opportunity cost:** Skip when existing evidence already selects a repair. A diagnostic replay or extra view delays that repair or a complete attempt; it is worthwhile only if the distinction changes the next action.

#### G. Reading a near-target motion more finely

**G1. Interpret motion progress without reducing it to one error**
- **When to use:** A motion the task needs warns, or leaves a residual, and the size of that residual could change whether you continue, correct or replan.
- **Method:** Compare target with achieved position and orientation separately, using earlier states or joint progression when they exist. Judge the residual against the prerequisite of the next action, not against a universal endpoint accuracy. Worsening translation does not by itself mean the rotation has stalled, and the reverse also holds.
- **Possible outcomes → next decisions:** The next action's prerequisite is met → continue. Not met, but progress is meaningful and nothing visibly obstructs → bounded same-target continuation, then reassess. Persistent stall or visible obstruction → revise the approach or the control. Conflicting cues or too little history → take one informative state or view, or the best-supported retry, without claiming a mechanical limit.
- **When to skip / opportunity cost:** Skip when the decision to continue is already settled. Inspection or waiting displaces task progress, a changed acquisition attempt, or a needed replan.

**G2. Continuation while the object is held**
- **When to use:** A motion that carries an object ends meaningfully off target, and choosing between a motion repair and a grasp redesign would change the next attempt; or a stopped motion could continue and the intended target has not been contradicted.
- **Method:** Compare the reached pose with its target and use existing observations to check whether the object is still held and whether anything obstructs the path. If it is held and the path looks clear, test one bounded correction toward the still-valid target without also changing contact geometry. Use the reached state if it is still available; otherwise test the repair in the next permitted execution. Afterwards compare the resulting pose and the object's behaviour with the original requirements, not with the controller status.
- **Possible outcomes → next decisions:** Error shrinks sufficiently and retention persists → resume the task, keep the recovery, and test downstream placement. Little progress or visible obstruction → reconsider the route or arm configuration instead of repeating the servo. Object lost → investigate contact and retention, not placement height. A persistent residual or a contradictory object-target relation → revisit target, geometry or contact assumptions. Inconclusive visibility or measurements → another available view if it changes the decision, otherwise return to useful execution without claiming a diagnosis.
- **When to skip / opportunity cost:** Skip when existing evidence already names the fault, or when the state is no longer usable. The extra observation and correction delay a fresh attempt or an alternate-route test; do not add checks merely for certainty.

#### H. Two further readings of a motion that did not arrive

**H1. Free-space approach that fails to arrive despite an accepted IK query**
- **When to use:** An approach outside the interaction region fails to arrive although the IK request was valid, and current observations show that the path and the tool are clear.
- **Method:** Compare target and measured position error and quaternion error, each against a tolerance that suits the task. If both are already adequate, continue. Otherwise try one same-target correction without changing the contact plan, then remeasure both errors.
- **Possible outcomes → next decisions:** Adequate pose after the correction → resume the same approach and keep the recovery for comparable failures. Persistent, substantial residual → stop repeating; compare planned with measured joint values, or test another feasible approach, and do not declare the region permanently infeasible. Unclear clearance, inconsistent state or an interrupted run → keep the uncertainty; use another available view or trace, or pursue a different supported attempt instead of repeating the check.
- **When to skip / opportunity cost:** Skip if arrival is already established, the comparison is already decisive, or contact is the likely limit. The correction displaces a different approach attempt or a targeted clearance observation; do not make it a compulsory probe.

**H2. Judge the last motion by the requirements of the operation that follows it**
- **When to use:** A nonterminal motion reports failure, or execution stops before the intended next operation can be evaluated.
- **Method:** Find the last motion that was attempted and the next operation that was actually reached. Compare the requested pose, the publicly measured pose, the error details and the relevant imagery against what that next operation needs. Check only the position, orientation, clearance or contact constraints that matter for it; positional proximity does not establish all of them. Use existing evidence before commissioning another physical trial.
- **Possible outcomes → next decisions:** The measured state satisfies the next operation → continue the existing plan. The state clearly violates it → correct or retry that motion before blaming the downstream manipulation. Inconclusive → obtain a relevant view or choose a bounded local retry, without claiming the missing prerequisite was established. An unattempted grasp is not a demonstrated grasp failure.
- **When to skip / opportunity cost:** Skip when existing evidence already decides between continuing and repairing. Extra inspection delays the next productive operation or a useful retry; do not repeat it merely to reconfirm.

### 4. Open conflicts

Each item below holds two prescriptions that were given under the same apparent situation. Treat them as live variants until the named observation is in hand.

**X1. After a verification-only rejection: change the acceptance rule, or keep it and continue the motion?**
- Variant A (tactic A4): keep target geometry, move acceptance to a setting the controller has demonstrably attained, and test it through the next physical action.
- Variant B (tactic A2): keep acceptance unchanged and re-command the same target for a bounded number of ticks, letting measured improvement govern.
- Deciding observation: read the residual, in position and orientation separately, against what the next action physically requires in your own scene. Residual already inside that margin → A. Residual outside the margin but shrinking over ticks that actually executed → B. Outside the margin and flat or growing → neither; the target, route, frame or contact is at fault. If the margin itself cannot be read from the scene, run B for one bounded round before touching acceptance.

**X2. Before the first attempt: screen the endpoints with planning queries, or go straight to execution?**
- Variant A: check approach, contact, transport and release endpoints for each arm or tool (exact limiting poses, orientation included) first, because one reachable pose says nothing about the route and a rejected later stage can end the run before earlier stages yield physical evidence.
- Variant B: attempt as soon as a plausible candidate exists; endpoint feasibility does not prove executable motion, and exhaustive orientation searches cost more than the attempt would.
- Deciding observation: whether a planning rejection at a later stage would stop the run before any physical stage has produced evidence. If so, take one cheap non-motion query per later endpoint, stop as soon as a usable candidate exists for each, and then execute (A). If the earliest physical stage is itself the main uncertainty and later stages can be reached by ordinary execution, go directly (B).

**X3. After a planning solution exists: reuse the stored solution, or solve again at the current state?**
- Variant A: reuse precomputed joint solutions, because a boolean pre-check followed by a fresh solve after motion does not preserve the route that was tested.
- Variant B: re-solve, because feasibility can depend on robot state and on how much of the task has already run.
- Deciding observation: whether the robot configuration and the scene at execution time match those at which the solution was found (object or receptacle displaced, arm in a different configuration, a changed invocation argument). Matching → A. Changed, or an earlier accepted pose now rejected → B, planning at a state where the query succeeds.

**X4. Possession check: wait for the lift the task already requires, or run a closure or lift trial earlier?**
- Variant A (tactic B1): let the required separating motion be the test and read the object's displacement against the hand's.
- Variant B (tactic B2): run an incremental closure or a short feasible lift before continuing.
- Deciding observation: whether the object visibly escaped or was left behind at closure although jaw and object appeared to overlap. If it did, closure behaviour is the open question → B. If closure looks clean and the required lift comes before any decision that depends on possession → A.

**X5. When evidence is ambiguous: fetch another view, or attach the measurement to an execution that already reaches that stage?**
- Variant A: take one discriminating view before the next attempt.
- Variant B: add no viewing move, because it changes the robot configuration and can alter what follows; collect the measurement during an execution that already reaches the stage.
- Deciding observation: whether the viewing pose is one the run reaches anyway, or one from which the next planned motion stays feasible with the same targets. If yes → A. If the viewing move would leave the arm somewhere that forces a new approach, or the object is already visible in frames you hold → B.

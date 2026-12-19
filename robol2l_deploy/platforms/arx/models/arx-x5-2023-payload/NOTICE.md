# X5-2023 payload model reference

The base URDF comes from the [pinned ARX SDK](https://github.com/ARXroboticsX/ARX5_beta/tree/c0f612fe7c9565b0e8c85871d9cd897334b15d7b).
The software installer checks the original SHA-256 and derives the left and
right inertial models locally. The expected model hashes and physical
assumptions are in the [reference payload configuration](../../../../../config/reference/arx-x5-2023-dual-payload.json).

Only the link6 inertial element is changed. The calculation includes the
official gripper contribution and the nominal Orbbec Gemini 305 body. Unknown
bracket mass, cable forces and grasped-object payload are excluded from this
reference. The calibration and workcell review must establish the locally
applicable payload. Model assets are obtained under upstream terms and stored
outside the versioned source tree.

# Regression tests

The public contract, model transport, experiment state, evidence, plan authorization and task bundle tests cover shared behavior. Platform-specific tests cover controller ownership, calibration, collision, gripper and lifecycle behavior. Browser scripts under `studio/tests/` verify the operator interface.

Run the documented discovery suite from this checkout. Tests use software fixtures and loopback. Linux-only process isolation, native SDK and browser tests require their declared environment. A skip or an import failure is recorded separately.

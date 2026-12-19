# Inspect devices and recover the ARX station

Use **Hardware** to inspect each arm's reported mode and faults, the last fresh feedback, and each of the three camera roles. An unavailable state appears separately for each device. The resident owner records native device faults, temperature and current. Temperature alerts are local monitoring settings, independent of the SDK's protective limits.

| Symptom | Operator check |
| --- | --- |
| One camera stopped updating | Check the camera identity and USB connection. The camera worker recovers independently. Require a fresh observation after reconnection. |
| The launcher cannot see the Runtime | Inspect the user-service journal and resident owner state. If the owner is healthy, use the idle console reload procedure. |
| The SDK reports a native fault or the owner is unhealthy | End the experiment and inspect both arms on site. Support both arms before any maintenance that can interrupt the controller. Use the recovery flow for the reported fault. |
| A command has an unknown outcome | Inspect the physical scene, native feedback and last command receipt. Keep the stop latch in effect until the operator resolves the outcome. |

Recovering the current hold uses fresh measured arm and gripper targets. An acknowledgement records what the controller accepted. Check that the arms are physically holding before removing support. Confirm any later return or new run separately.

The operator guide explains the [stop and recovery controls](operator-reference.md#4-stop-and-recover). Device role and service setup are in the [installation guide](install-and-reproduce.md).

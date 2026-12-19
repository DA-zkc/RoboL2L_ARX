# RoboL2L deployment · ARX X5

[Project](https://robolearn2learn.github.io/) · [Real-robot demonstrations](https://robolearn2learn.github.io/#real)

This is the ARX X5 deployment of RoboL2L. Use Studio to run a code-as-policy experiment with or without Meta guidance and export the generated programs, observations and execution records.

![ARX X5 Studio Experiment desk](docs/images/experiment-desk.png)

*Read-only software example; no robot is connected.*

## Reproduce an experiment

**Reference setup:** Ubuntu 24.04 x86-64, Python 3.12, two ARX X5 (2023) arms, fixed Orbbec Gemini 335 and one Gemini 305 per wrist.

1. **Get the code.** Clone the [deployment repository](https://github.com/DA-zkc/RoboL2L_ARX), or extract the [verified release archive](docs/ubuntu-preflight.md#1-check-the-release-before-installing-dependencies). Record the commit or archive digest.
2. **Set up your workcell.** Follow the [installation and commissioning guide](docs/install-and-reproduce.md). Use your own accepted calibration and starting target; the example configuration is not a live station.
3. **Open Studio** from the commissioned checkout: `bash scripts/start-studio.sh`. Open the [local launcher](http://127.0.0.1:8772/) and follow [Run the first experiment](docs/reproduce.md) to set the task and Meta condition, review the run and export an evidence ZIP.

## Reference

[Offline preview and software checks](docs/maintenance.md) · [Operator reference](docs/operator-reference.md) · [License and attribution](LICENSING.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)

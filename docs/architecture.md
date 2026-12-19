# Source architecture

## Package boundaries

- `robol2l_deploy/common/` contains robot-independent contracts, numeric operations, file handling, evidence and reusable helpers. It never imports a controller.
- `robol2l_deploy/platforms/arx/` contains the installed platform's hardware drivers, adapter services, workcell configuration and the console composition root.
- `robol2l_deploy/cap/`, `runtime.py`, `launcher.py` and `web.py` compose the installed platform into the experiment protocol. They retain platform-specific behavior and are reviewed as integration code.
- `experiment_player/` contains the shared experiment data, task bundle format and loopback HTTP framework. Its entry point delegates to the platform console.
- `cap_harness/` contains the pinned ASPIRE API and its documented deployment patch. The two branches preserve tested platform-specific patch variants, with explicit upstream hashes.
- `studio/` provides the platform-specific operator interface and separate no-hardware fixtures.
- `config/reference/` contains readonly samples and measurements, and `config/dependencies/` contains the dependency locks. Local station state lives under `.robol2l/`.
- `references/meta/` contains optional immutable guidance material for experiment import.

The source checkout is the deployment artifact. Editable installation enables its Python entry points while retaining the checked-in configuration and native source paths.

## Ownership and compatibility

Stop any existing Runtime and support the device before migrating a local station. The shared hardware lock coordinates both the previous and current local-state locations. Historical experiment ZIP data tags can be read as input. The writer emits the RoboL2L bundle format. Old robot implementation modules are excluded from the new platform checkout.

The preflight, branch tests and Studio software checks are separate from hardware commissioning. Never open hardware to verify the source archive.

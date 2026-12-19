# Sources and notices

This is a source snapshot of the ARX deployment work in https://github.com/Wzz-D/RoboL2L, including deployment-specific changes. Original source snapshot commit `373387ef4db94497dc915922619ec823569c72e9` (2026-11-24); the captured working tree included local changes. A public repository is not itself a new blanket license grant.

- `cap_harness/` is derived from ASPIRE. Its Apache-2.0 license, NOTICE, source commit, original hashes and local patch manifest remain in that directory. `patches/aspire_deployment.patch` records deployment changes.
- `robol2l_deploy/UPSTREAM-LICENSE` retains the related upstream license text.
- ARX gripper geometry and SDK-derived payload URDFs are fetched and generated locally; the source notices are in `robol2l_deploy/platforms/arx/models/*/NOTICE.md`; see those notices for the exact scope and source versions.
- The ARX vendor SDK, SAM3 model source and weights are external dependencies. Their lock files identify upstream repositories and versions. Obtain and use them under their own terms; they are not bundled here.

- The console stylesheet and grouped layout reference `DA-zkc/RoboL2L_Franka` at commit `65a6d2b38961ecb4ab8398c5768174d003e2a788`; ARX-specific extensions preserve this deployment's control paths.
- `references/meta/` contains two immutable dual-arm guidance snapshots from `Wzz-D/RoboL2L` at commit `39436af64de7c0c1b6bc1ff86c18d85fecd51e02`. The reference Markdown files and corresponding import archives are in `references/meta/`; the top-level ZIP files package each unchanged Markdown document for individual import. See `references/meta/README.md` for provenance. These references do not run upstream training processes.

No additional license is assigned to code whose original license is not established by these notices.

The Studio UI includes [Lucide icons](studio/static/assets/lucide-LICENSE.txt) and [Manrope](studio/static/assets/manrope-LICENSE.txt). Their bundled notices apply to those assets.

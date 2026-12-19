# Deployment configuration

`reference/` contains immutable sample stations and reference measurements. `dependencies/` records SDK and model versions. Root settings configure platform services. Review the platform workcell guide before use. Create and activate a local station with actual device identities, calibration transforms and reviewed motion configuration.

Dependency locks describe the requirements of this checkout. Local credentials and generated station files belong in the ignored `.robol2l/` workspace. Stop a previous installation before migrating its local data. Existing device locks are also honored during migration.

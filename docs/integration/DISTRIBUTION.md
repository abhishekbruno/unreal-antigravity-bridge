# Local distribution

Build a source-only plugin ZIP with:

```powershell
python -m unreal_antigravity_bridge.project.package --output dist/unreal-antigravity-bridge-0.1.0.zip
```

The builder uses only Python's standard library. It fixes entry order, timestamps,
permissions and line endings, and stores an SHA-256 manifest. It refuses overwrites,
symbolic links and recognizable credential patterns. Only named source directories,
documentation and license files are eligible. This credential-pattern check does
not replace a full release security review.

Engine binaries, native build products, caches, user settings, live project assets,
logs and credentials are excluded. The native world-state extension ships as source;
compile it locally with `scripts/build_world_state.ps1` using your existing Unreal
installation. This avoids redistributing proprietary engine binaries.

Install the ZIP with Antigravity's native `agy plugin install <zip>` command. Set
the project, engine and loopback endpoint through the plugin's local configuration.
The stdio gateway remains read-only unless explicitly started with an approved plan.
For removal, use `agy plugin uninstall unreal-antigravity-bridge`. Project assets,
snapshots and journals are deliberately retained; removal is not a rollback.

Every generated archive is marked **UNCERTIFIED**. Packaging does not run tests,
activate inference, publish a release or declare a gameplay benchmark successful.
Release certification requires the master directive's regression, security, native
activation, persistence, recovery and complete playable-game gates.

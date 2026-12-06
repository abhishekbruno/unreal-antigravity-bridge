# Local native build prerequisites

The native read-only extension uses the existing Unreal Engine 5.8.4, MSVC and
Windows SDK installation. On 2026-12-05 the user authorized missing prerequisite
installation. Microsoft's existing, validly signed Visual Studio Installer added
only `Microsoft.Net.Component.4.8.SDK` to the existing Build Tools instance.
Installer exit code: 0. No reboot was requested or performed. The SDK registry
entry, `metahost.h` header and x64 `mscoree.lib` were present afterward.

The .NET Framework SDK is a Microsoft-licensed local build prerequisite, not an
open-source dependency or an inference service. Its installer may contact Microsoft
download/update endpoints. No account, API key, cloud subscription, paid quota or
billing activation is required by this integration. The SDK is not bundled with the
bridge; its original Microsoft license remains applicable.

Official component reference:
[Visual Studio Build Tools components](https://learn.microsoft.com/en-us/visualstudio/install/workload-component-id-vs-build-tools?view=vs-2022).
Official installation interface:
[Visual Studio command-line parameters](https://learn.microsoft.com/en-us/visualstudio/install/use-command-line-parameters-to-install-visual-studio).

The local build completed after correcting the UE 5.8 `RaiseScriptError` signature.
MSVC 14.51 generated a non-preferred-toolchain warning, and existing engine headers
generated deprecation warnings. No compiler replacement was installed merely to
remove those warnings. The optional Visual Studio IDE integration SDK was not
installed because it was not needed to compile the plugin.

Use `scripts/build_world_state.ps1` for future builds. It disables remote executors
and leaves UE 5.8's mandatory UBA executor in local, non-detoured mode. It does not
run tests, install prerequisites, modify a live project or activate a paid service.

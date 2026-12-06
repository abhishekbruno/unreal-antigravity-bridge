<# Build the optional editor extension locally. Does not install it or run tests. #>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$EngineRoot,
    [Parameter(Mandatory = $true)][string]$OutputDirectory
)
$ErrorActionPreference = 'Stop'
$engineDirectory = (Resolve-Path -LiteralPath $EngineRoot).Path
$sourceDirectory = Join-Path $PSScriptRoot '..\unreal\AntigravityWorldState'
$outputRoot = [System.IO.Path]::GetFullPath($OutputDirectory)
if (Test-Path -LiteralPath $outputRoot) {
    throw 'Use a new output directory. Existing build artifacts will not be overwritten.'
}
$ubt = Join-Path $engineDirectory 'Engine\Binaries\DotNET\UnrealBuildTool\UnrealBuildTool.dll'
$dotnet = Join-Path $engineDirectory 'Engine\Binaries\ThirdParty\DotNet\10.0\win-x64\dotnet.exe'
if (!(Test-Path -LiteralPath $ubt) -or !(Test-Path -LiteralPath $dotnet)) {
    throw 'Expected Unreal 5.8 build tools were not found. No dependencies were downloaded.'
}
$hostDirectory = Join-Path $outputRoot 'HostProject'
$pluginDirectory = Join-Path $hostDirectory 'Plugins\AntigravityWorldState'
New-Item -ItemType Directory -Path $pluginDirectory -Force | Out-Null
foreach ($name in @('AntigravityWorldState.uplugin', 'Source', 'Config', 'LICENSE', 'README.md')) {
    Copy-Item -LiteralPath (Join-Path $sourceDirectory $name) -Destination $pluginDirectory -Recurse
}
$project = Join-Path $hostDirectory 'HostProject.uproject'
@{
    FileVersion = 3
    Plugins = @(@{ Name = 'AntigravityWorldState'; Enabled = $true })
} | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $project -Encoding UTF8
$plugin = Join-Path $pluginDirectory 'AntigravityWorldState.uplugin'
$buildLog = Join-Path $outputRoot 'local-build.log'
& $dotnet $ubt UnrealEditor Win64 Development "-Project=$project" "-plugin=$plugin" `
    -noubtmakefiles -nohotreload -NoUBA -NoXGE -NoFASTBuild -NoSNDBS "-log=$buildLog"
if ($LASTEXITCODE -ne 0) {
    throw "Native build failed with exit code $LASTEXITCODE. See $buildLog"
}
$dll = Join-Path $pluginDirectory 'Binaries\Win64\UnrealEditor-AntigravityWorldState.dll'
if (!(Test-Path -LiteralPath $dll)) { throw 'Build returned success without the expected editor DLL.' }
@{
    status = 'compiled_not_tested'
    plugin = $pluginDirectory
    binarySha256 = (Get-FileHash -LiteralPath $dll -Algorithm SHA256).Hash
    testsRun = $false
} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $outputRoot 'build-result.json') -Encoding UTF8
Write-Output "Compiled plugin: $pluginDirectory"

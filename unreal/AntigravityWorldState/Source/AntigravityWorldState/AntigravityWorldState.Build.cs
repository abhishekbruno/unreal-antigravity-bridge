using UnrealBuildTool;

public class AntigravityWorldState : ModuleRules
{
    public AntigravityWorldState(ReadOnlyTargetRules Target) : base(Target)
    {
        PCHUsage = ModuleRules.PCHUsageMode.UseExplicitOrSharedPCHs;
        PrivateDependencyModuleNames.AddRange(new[] {
            "Core", "CoreUObject", "Engine", "UnrealEd", "ToolsetRegistry"
        });
    }
}

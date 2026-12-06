#pragma once

#include "CoreMinimal.h"
#include "ToolsetRegistry/ToolsetDefinition.h"
#include "BridgeWorldStateToolset.generated.h"

/** Conservative coverage of the current editor world; no objects are changed. */
USTRUCT()
struct FBridgeWorldState
{
    GENERATED_BODY()

    /** Contract version consumed by the bridge. */
    UPROPERTY() int32 SchemaVersion = 1;
    /** Changes whenever this module is reloaded or the editor restarts. */
    UPROPERTY() FString EditorSession;
    /** Changes when the world object is replaced, including a map reload. */
    UPROPERTY() FString WorldInstance;
    /** Long package name of the persistent world. */
    UPROPERTY() FString Level;
    /** True while an editor play world exists. */
    UPROPERTY() bool PieRunning = false;
    /** True only for a single persistent level with no external object storage. */
    UPROPERTY() bool SinglePackage = false;
    /** Loaded level package names, including the persistent level. */
    UPROPERTY() TArray<FString> LoadedLevels;
    /** Number of configured streaming levels, including unloaded ones. */
    UPROPERTY() int32 StreamingLevelCount = 0;
    /** Loaded dirty non-transient content packages throughout the editor. */
    UPROPERTY() TArray<FString> DirtyPackages;
};

/** Reads world lifecycle identity and conservative map snapshot coverage. */
UCLASS()
class UBridgeWorldStateToolset : public UToolsetDefinition
{
    GENERATED_BODY()
public:
    /** Returns current editor state; raises if no persistent editor world exists. */
    UFUNCTION(meta=(AICallable), Category="Antigravity")
    static FBridgeWorldState GetWorldState();
};

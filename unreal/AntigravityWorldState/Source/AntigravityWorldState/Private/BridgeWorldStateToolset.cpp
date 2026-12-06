#include "BridgeWorldStateToolset.h"
#include "Editor.h"
#include "Engine/Level.h"
#include "Engine/World.h"
#include "Kismet/KismetSystemLibrary.h"
#include "UObject/Package.h"
#include "UObject/UObjectIterator.h"

FBridgeWorldState UBridgeWorldStateToolset::GetWorldState()
{
    FBridgeWorldState Result;
    UWorld* World = GEditor ? GEditor->GetEditorWorldContext().World() : nullptr;
    if (!World || !World->PersistentLevel)
    {
        UKismetSystemLibrary::RaiseScriptError(TEXT("No persistent editor world is available."));
        return Result;
    }

    static const FString Session = FGuid::NewGuid().ToString();
    static TMap<TWeakObjectPtr<UWorld>, FString> WorldIds;
    for (auto It = WorldIds.CreateIterator(); It; ++It)
    {
        if (!It.Key().IsValid()) { It.RemoveCurrent(); }
    }
    const TWeakObjectPtr<UWorld> Key(World);
    if (!WorldIds.Contains(Key)) { WorldIds.Add(Key, FGuid::NewGuid().ToString()); }
    Result.EditorSession = Session;
    Result.WorldInstance = WorldIds.FindChecked(Key);
    Result.Level = World->GetOutermost()->GetName();
    Result.PieRunning = GEditor->PlayWorld != nullptr;
    Result.StreamingLevelCount = World->GetStreamingLevels().Num();
    Result.SinglePackage = !World->IsPartitionedWorld()
        && Result.StreamingLevelCount == 0
        && World->GetLevels().Num() == 1
        && World->GetCurrentLevel() == World->PersistentLevel
        && !World->PersistentLevel->IsUsingExternalActors()
        && !World->PersistentLevel->IsUsingActorFolders();
    for (ULevel* Level : World->GetLevels())
    {
        if (!Level) { Result.SinglePackage = false; continue; }
        Result.LoadedLevels.AddUnique(Level->GetOutermost()->GetName());
    }
    for (TObjectIterator<UObject> It; It; ++It)
    {
        if (It->IsIn(World) && It->GetExternalPackage() != nullptr)
        {
            Result.SinglePackage = false;
        }
    }
    for (TObjectIterator<UPackage> It; It; ++It)
    {
        if (It->IsDirty() && *It != GetTransientPackage()
            && !It->HasAnyPackageFlags(PKG_CompiledIn))
        {
            Result.DirtyPackages.AddUnique(It->GetName());
        }
    }
    Result.LoadedLevels.Sort();
    Result.DirtyPackages.Sort();
    return Result;
}

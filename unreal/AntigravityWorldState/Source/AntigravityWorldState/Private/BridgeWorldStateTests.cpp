#if WITH_DEV_AUTOMATION_TESTS

#include "BridgeWorldStateToolset.h"
#include "Editor.h"
#include "Engine/World.h"
#include "Misc/AutomationTest.h"
#include "UObject/Package.h"

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FBridgeWorldStateReadTest,
    "Antigravity.WorldState.ReadDoesNotModifyWorld",
    EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

bool FBridgeWorldStateReadTest::RunTest(const FString& Parameters)
{
    UWorld* World = GEditor ? GEditor->GetEditorWorldContext().World() : nullptr;
    if (!World || !World->PersistentLevel)
    {
        AddError(TEXT("Open a saved disposable editor level before this test."));
        return false;
    }
    const bool WasDirty = World->GetOutermost()->IsDirty();
    const FBridgeWorldState First = UBridgeWorldStateToolset::GetWorldState();
    const FBridgeWorldState Second = UBridgeWorldStateToolset::GetWorldState();
    TestEqual(TEXT("Schema contract"), First.SchemaVersion, 1);
    TestEqual(TEXT("Selected world"), First.Level, World->GetOutermost()->GetName());
    TestFalse(TEXT("Editor identity exists"), First.EditorSession.IsEmpty());
    TestFalse(TEXT("World identity exists"), First.WorldInstance.IsEmpty());
    TestEqual(TEXT("Session stable across reads"), First.EditorSession, Second.EditorSession);
    TestEqual(TEXT("World stable across reads"), First.WorldInstance, Second.WorldInstance);
    TestEqual(TEXT("Read preserves dirtiness"), World->GetOutermost()->IsDirty(), WasDirty);
    if (First.SinglePackage)
    {
        TestEqual(TEXT("No configured streaming levels"), First.StreamingLevelCount, 0);
        TestEqual(TEXT("Exactly one loaded level"), First.LoadedLevels.Num(), 1);
        TestFalse(TEXT("Not partitioned"), World->IsPartitionedWorld());
    }
    return true;
}

#endif

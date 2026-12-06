#include "Modules/ModuleManager.h"
#include "ToolsetRegistry/UToolsetRegistry.h"
#include "BridgeWorldStateToolset.h"

class FAntigravityWorldStateModule : public IModuleInterface
{
    void StartupModule() override
    {
        UToolsetRegistry::RegisterToolsetClass(UBridgeWorldStateToolset::StaticClass());
    }
    void ShutdownModule() override
    {
        UToolsetRegistry::UnregisterToolsetClass(UBridgeWorldStateToolset::StaticClass());
    }
};
IMPLEMENT_MODULE(FAntigravityWorldStateModule, AntigravityWorldState)

using Xunit;

namespace NBL.Tests;

public sealed class LaunchParamsTests : IDisposable
{
    private readonly string _dir = Directory.CreateTempSubdirectory("nbl-launch-").FullName;

    public void Dispose()
    {
        try { Directory.Delete(_dir, true); } catch { }
    }

    private Configurator CreateRegistry()
    {
        var registry = new Configurator(Path.Combine(_dir, "c.json"));
        registry.ReadSync(true);
        registry.AddSection("bf2142");
        return registry;
    }

    private static Game CreateGame(Configurator registry) =>
        new(null!, registry, "bf2142", "Battlefield 2142", "BF2142", ["bf2142.exe"],
        [
            new LaunchParamBool { Id = "fullscreen", Name = "Full screen", Description = null, ShortDescription = null },
            new LaunchParamCustom { Id = "customparam", Name = "Custom", Description = null, ShortDescription = null }
        ]);

    [Fact]
    public async Task SavedParams_Defaults_AllowWideResolutions()
    {
        Configurator registry = CreateRegistry();

        string[] args = CreateGame(registry).BuildSavedLaunchParams();

        Assert.Equal(["+widescreen", "1"], args.Take(2));
        Assert.DoesNotContain("+fullscreen", args);
        await registry.Write();
    }

    [Fact]
    public async Task SavedParams_FullScreenWithWideScreenOffFromOldConfig_StillAllowWideResolutions()
    {
        Configurator registry = CreateRegistry();
        registry.Set("bf2142", "launch.fullscreen", true);
        registry.Set("bf2142", "launch.widescreen", false);

        string[] args = CreateGame(registry).BuildSavedLaunchParams();

        Assert.Equal(["+widescreen", "1", "+fullscreen", "1"], args.Take(4));
        await registry.Write();
    }
}

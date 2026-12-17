using NBL.Models;
using NBL.Services;
using Xunit;

namespace NBL.Tests;

public sealed class ProfileSettingsSyncTests : IDisposable
{
    private const string GameId = "bf2142";

    private readonly string _root = Directory.CreateTempSubdirectory("nbl-sync-").FullName;
    private readonly Configurator _registry;

    private string Profiles => Path.Combine(_root, "Profiles");

    // What the game writes into a new account profile at the first login (seen in Wine).
    private const string GameNewProfileVideo = """
VideoSettings.setTerrainQuality 1
VideoSettings.setGeometryQuality 1
VideoSettings.setLightingQuality 1
VideoSettings.setDynamicLightingQuality 0
VideoSettings.setDynamicShadowsQuality 0
VideoSettings.setEffectsQuality 1
VideoSettings.setTextureQuality 2
VideoSettings.setTextureFilteringQuality 1
VideoSettings.setResolution 800x600@60Hz
VideoSettings.setAntialiasing Off
VideoSettings.setViewDistanceScale 0.75
VideoSettings.setUseBloom 0
VideoSettings.setVideoOptionScheme 0
""";

    private const string GameNewProfileAudio = """
AudioSettings.setVoipEnabled 1
AudioSettings.setVoipPlaybackVolume 1
AudioSettings.setVoipCaptureVolume 1
AudioSettings.setVoipCaptureThreshold 0.1
AudioSettings.setVoipBoostEnabled 0
AudioSettings.setVoipUsePushToTalk 1
AudioSettings.setProvider "software"
AudioSettings.setSoundQuality "Low"
AudioSettings.setEffectsVolume 1
AudioSettings.setMusicVolume 0.5
AudioSettings.setHelpVoiceVolume 0.5
AudioSettings.setEnglishOnlyVoices 0
AudioSettings.setEnableEAX 1
""";

    public ProfileSettingsSyncTests()
    {
        _registry = new Configurator(Path.Combine(_root, "config.json"));
        _registry.ReadSync(true);
        _registry.AddSection(GameId);
    }

    public void Dispose()
    {
        try { Directory.Delete(_root, true); } catch { }
    }

    private ProfileSettingsSync Create() => new(_registry, GameId, () => new DisplayMode(2560, 1440, 144));

    private void Put(string profile, string file, string text)
    {
        string dir = Path.Combine(Profiles, profile);
        Directory.CreateDirectory(dir);
        File.WriteAllText(Path.Combine(dir, file), text);
    }

    private void PutGlobal(string defaultUser, string lastOnlineUser) =>
        Put("", "Global.con",
            $"GlobalSettings.setDefaultUser \"{defaultUser}\"\nGlobalSettings.setLastOnlineUser \"{lastOnlineUser}\"\n");

    private void PutAccount(string folder, string account)
    {
        Put(folder, "Profile.con", $"LocalProfile.setName \"{account}\"\nLocalProfile.setEAOnlineMasterAccount \"{account}\"\n");
        Put(folder, "Video.con", GameNewProfileVideo);
        Put(folder, "Audio.con", GameNewProfileAudio);
    }

    private GameVideoSettings Video(string profile) =>
        new VideoSettingsService(Path.Combine(Profiles, profile, "Video.con")).Load();

    private GameAudioSettings Audio(string profile) =>
        new AudioSettingsService(Path.Combine(Profiles, profile, "Audio.con")).Load();

    [Fact]
    public void FindPlayerProfile_RememberedAccount_ReturnsIt()
    {
        PutGlobal("0002", "someone");
        PutAccount("0002", "someone");

        Assert.Equal(Path.Combine(Profiles, "0002"), ProfileSettingsSync.FindPlayerProfile(Profiles));
    }

    [Fact]
    public void FindPlayerProfile_NotRemembered_ReturnsLastOnlineAccountsNewestProfile()
    {
        PutGlobal("", "someone");
        PutAccount("0001", "other");
        PutAccount("0002", "someone");
        PutAccount("0003", "someone");
        File.SetLastWriteTimeUtc(Path.Combine(Profiles, "0002", "Profile.con"), DateTime.UtcNow);
        File.SetLastWriteTimeUtc(Path.Combine(Profiles, "0003", "Profile.con"), DateTime.UtcNow.AddHours(-1));

        Assert.Equal(Path.Combine(Profiles, "0002"), ProfileSettingsSync.FindPlayerProfile(Profiles));
    }

    [Fact]
    public void FindPlayerProfile_NoAccountYet_ReturnsDefault()
    {
        PutGlobal("", "");
        Put("Default", "Video.con", GameNewProfileVideo);

        Assert.Equal(Path.Combine(Profiles, "Default"), ProfileSettingsSync.FindPlayerProfile(Profiles));
    }

    [Fact]
    public void GetVideo_NotConfigured_UsesMonitorResolutionAndHighQuality()
    {
        GameVideoSettings video = Create().GetVideo();

        Assert.Equal((2560, 1440, 144), (video.ResolutionWidth, video.ResolutionHeight, video.RefreshRate));
        Assert.Equal(3, video.TerrainQuality);
    }

    [Fact]
    public void Sync_FirstRun_KeepsExistingAccountsAndUpdatesDefault()
    {
        Put("Default", "Video.con", GameNewProfileVideo);
        PutAccount("0002", "someone");

        Create().Sync(Profiles, isShared: false, "respy");

        Assert.Equal(2560, Video("Default").ResolutionWidth);
        Assert.Equal(800, Video("0002").ResolutionWidth);
        Assert.Equal("Low", Audio("0002").SoundQuality);
    }

    [Fact]
    public void Sync_ProfileCreatedSinceLastRun_GetsLauncherSettingsOnce()
    {
        var sync = Create();
        PutAccount("0002", "someone");
        sync.Sync(Profiles, isShared: false, "respy");

        PutAccount("0003", "someone");
        sync.Sync(Profiles, isShared: false, "respy");

        Assert.Equal(800, Video("0002").ResolutionWidth);
        Assert.Equal(2560, Video("0003").ResolutionWidth);
        Assert.Equal(3, Video("0003").TerrainQuality);
        Assert.Equal("High", Audio("0003").SoundQuality);
        Assert.Contains("VideoSettings.setVideoOptionScheme 3", File.ReadAllLines(Path.Combine(Profiles, "0003", "Video.con")));

        // The player changes the new profile in-game: the next sync keeps it.
        Put("0003", "Video.con", GameNewProfileVideo);
        sync.Sync(Profiles, isShared: false, "respy");

        Assert.Equal(800, Video("0003").ResolutionWidth);
    }

    [Fact]
    public void Sync_ProfilesFolderDeleted_RecreatedProfileWithSameNameIsNew()
    {
        var sync = Create();
        PutAccount("0001", "someone");
        sync.Sync(Profiles, isShared: false, "respy");

        // The player deletes the Profiles folder; the next launch sees it empty.
        Directory.Delete(Profiles, true);
        Directory.CreateDirectory(Profiles);
        sync.Sync(Profiles, isShared: false, "respy");

        PutAccount("0001", "someone");
        sync.Sync(Profiles, isShared: false, "respy");

        Assert.Equal(2560, Video("0001").ResolutionWidth);
    }

    [Fact]
    public void Sync_KnownProfilesArePerPlatform()
    {
        var sync = Create();
        sync.Sync(Profiles, isShared: false, "respy");
        PutAccount("0001", "someone");

        sync.Sync(Profiles, isShared: false, "novgames");

        Assert.Equal(800, Video("0001").ResolutionWidth);
    }

    [Fact]
    public void Sync_SharedFolder_WritesNothing()
    {
        var sync = Create();
        Put("Default", "Video.con", GameNewProfileVideo);
        sync.Sync(Profiles, isShared: true, "respy");

        Assert.Equal(800, Video("Default").ResolutionWidth);
        Assert.False(_registry.HasOption(GameId, "profiles.known.respy"));
    }

    [Fact]
    public void ApplyToAll_WritesDefaultAndEveryAccount()
    {
        Put("Default", "Video.con", GameNewProfileVideo);
        PutAccount("0001", "someone");
        PutAccount("0002", "other");
        var video = new GameVideoSettings { ResolutionWidth = 1920, ResolutionHeight = 1080, RefreshRate = 60 };

        Create().ApplyToAll(Profiles, video, null);

        Assert.All(new[] { "Default", "0001", "0002" }, profile => Assert.Equal(1920, Video(profile).ResolutionWidth));
        Assert.Equal("Low", Audio("0001").SoundQuality);
    }

    [Fact]
    public void SavedLauncherSettings_AreUsedForNewProfiles()
    {
        var sync = Create();
        sync.SaveVideo(new GameVideoSettings { ResolutionWidth = 1920, ResolutionHeight = 1200, RefreshRate = 75, TerrainQuality = 2 });
        sync.Sync(Profiles, isShared: false, "respy");

        PutAccount("0001", "someone");
        sync.Sync(Profiles, isShared: false, "respy");

        Assert.Equal((1920, 1200, 75), (Video("0001").ResolutionWidth, Video("0001").ResolutionHeight, Video("0001").RefreshRate));
        Assert.Equal(2, Video("0001").TerrainQuality);
    }

    [Fact]
    public void VideoApply_KeepsUnknownLinesAndAddsMissingOnes()
    {
        string[] lines = { "VideoSettings.setResolution 800x600@60Hz", "VideoSettings.setSomethingNew 7" };

        string[] result = VideoSettingsService.Apply(lines, new GameVideoSettings());

        Assert.Contains("VideoSettings.setSomethingNew 7", result);
        Assert.Contains("VideoSettings.setResolution 1920x1080@60Hz", result);
        Assert.Contains("VideoSettings.setTerrainQuality 3", result);
        Assert.Single(result, line => line.StartsWith("VideoSettings.setResolution "));
    }
}

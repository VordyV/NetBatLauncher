using System.Text.RegularExpressions;
using NBL.Models;

namespace NBL.Services;

public sealed class ProfileSettingsSync
{
    public const string VideoOption = "settings.video";
    public const string AudioOption = "settings.audio";
    private const string KnownProfilesOption = "profiles.known.";
    private const string DefaultProfile = "Default";

    private static readonly object Gate = new();

    private readonly Configurator Registry;
    private readonly string GameId;
    private readonly Func<DisplayMode?> CurrentDisplayMode;

    public ProfileSettingsSync(Configurator registry, string gameId, Func<DisplayMode?>? currentDisplayMode = null)
    {
        Registry = registry;
        GameId = gameId;
        CurrentDisplayMode = currentDisplayMode ?? (() => new DisplayModeService().GetCurrentMode());
    }

    public GameVideoSettings GetVideo()
    {
        if (Registry.HasOption(GameId, VideoOption))
            return Registry.Get<GameVideoSettings>(GameId, VideoOption);

        GameVideoSettings video = VideoSettingsService.Parse(SplitLines(ProfileService.FallbackVideo));
        DisplayMode? mode = TryGetDisplayMode();

        if (mode != null)
        {
            video.ResolutionWidth = mode.Width;
            video.ResolutionHeight = mode.Height;
            video.RefreshRate = mode.RefreshRate;
        }

        return video;
    }

    public GameAudioSettings GetAudio() =>
        Registry.HasOption(GameId, AudioOption)
            ? Registry.Get<GameAudioSettings>(GameId, AudioOption)
            : AudioSettingsService.Parse(SplitLines(ProfileService.FallbackAudio));

    public void SaveVideo(GameVideoSettings video) => Registry.Set(GameId, VideoOption, video);

    public void SaveAudio(GameAudioSettings audio) => Registry.Set(GameId, AudioOption, audio);

    public void Sync(string profilesRoot, bool isShared, string clientId)
    {
        if (isShared || !Registry.HasSection(GameId))
            return;

        lock (Gate)
        {
            GameVideoSettings video = GetVideo();
            GameAudioSettings audio = GetAudio();

            // Default is only used before the login, so it always follows the launcher.
            Apply(Path.Combine(profilesRoot, DefaultProfile), video, audio);

            string option = KnownProfilesOption + clientId;
            string[] accounts = GetAccountProfiles(profilesRoot);
            string[]? known = Registry.Get<string[]?>(GameId, option, null);

            // On the first run for a platform, existing profiles may hold the player's own choices.
            if (known != null)
            {
                foreach (string name in accounts.Except(known, StringComparer.OrdinalIgnoreCase))
                {
                    Apply(Path.Combine(profilesRoot, name), video, audio);
                    Logger.Info($"Launcher settings applied to new profile '{name}' ({clientId})");
                }
            }

            if (known == null || !accounts.SequenceEqual(known, StringComparer.OrdinalIgnoreCase))
                Registry.Set(GameId, option, accounts);
        }
    }

    public void ApplyToAll(string profilesRoot, GameVideoSettings? video, GameAudioSettings? audio)
    {
        lock (Gate)
        {
            Apply(Path.Combine(profilesRoot, DefaultProfile), video, audio);

            foreach (string name in GetAccountProfiles(profilesRoot))
                Apply(Path.Combine(profilesRoot, name), video, audio);
        }
    }

    public static string FindPlayerProfile(string profilesRoot)
    {
        string[] global = ReadLines(Path.Combine(profilesRoot, "Global.con"));

        string? defaultUser = GetQuoted(global, "GlobalSettings.setDefaultUser");
        if (!string.IsNullOrWhiteSpace(defaultUser) &&
            Path.GetFileName(defaultUser) == defaultUser &&
            Directory.Exists(Path.Combine(profilesRoot, defaultUser)))
        {
            return Path.Combine(profilesRoot, defaultUser);
        }

        // One account can have several soldiers; the profile written last was played last.
        string? lastOnlineUser = GetQuoted(global, "GlobalSettings.setLastOnlineUser");
        if (!string.IsNullOrWhiteSpace(lastOnlineUser))
        {
            string? match = GetAccountProfiles(profilesRoot)
                .Select(name => Path.Combine(profilesRoot, name, "Profile.con"))
                .Where(path => string.Equals(
                    GetQuoted(ReadLines(path), "LocalProfile.setEAOnlineMasterAccount"),
                    lastOnlineUser,
                    StringComparison.OrdinalIgnoreCase))
                .OrderByDescending(File.GetLastWriteTimeUtc)
                .FirstOrDefault();

            if (match != null)
                return Path.GetDirectoryName(match)!;
        }

        return Path.Combine(profilesRoot, DefaultProfile);
    }

    public static string[] GetAccountProfiles(string profilesRoot) =>
        Directory.Exists(profilesRoot)
            ? Directory.GetDirectories(profilesRoot)
                .Select(Path.GetFileName)
                .Where(name => name != null && Regex.IsMatch(name, @"^\d+$"))
                .Select(name => name!)
                .OrderBy(name => name, StringComparer.Ordinal)
                .ToArray()
            : Array.Empty<string>();

    private static void Apply(string profileDir, GameVideoSettings? video, GameAudioSettings? audio)
    {
        if (video != null)
            Rewrite(Path.Combine(profileDir, "Video.con"), lines => VideoSettingsService.Apply(lines, video));

        if (audio != null)
            Rewrite(Path.Combine(profileDir, "Audio.con"), lines => AudioSettingsService.Apply(lines, audio));
    }

    private static void Rewrite(string path, Func<string[], string[]> change)
    {
        if (!File.Exists(path))
            return;

        string[] lines = File.ReadAllLines(path);
        string[] updated = change(lines);

        if (!updated.SequenceEqual(lines))
            File.WriteAllLines(path, updated);
    }

    private DisplayMode? TryGetDisplayMode()
    {
        try { return CurrentDisplayMode(); }
        catch (Exception ex)
        {
            Logger.Warning($"Display mode detection failed: {ex.Message}");
            return null;
        }
    }

    private static string[] ReadLines(string path) =>
        File.Exists(path) ? File.ReadAllLines(path) : Array.Empty<string>();

    private static string[] SplitLines(string text) =>
        text.Split('\n').Select(line => line.TrimEnd('\r')).ToArray();

    private static string? GetQuoted(IEnumerable<string> lines, string setting)
    {
        foreach (string line in lines)
        {
            Match match = Regex.Match(line, $@"^\s*{Regex.Escape(setting)}\s+""([^""]*)""");
            if (match.Success)
                return match.Groups[1].Value.Trim();
        }

        return null;
    }
}

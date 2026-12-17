using System;
using System.IO;
using System.Threading;
using System.Threading.Tasks;

namespace NBL.Services;

public sealed class ProfileService
{
    private readonly string StoragePath;
    private readonly string ActiveProfilesPath;
    private readonly string LivePath;

    // true, если Profiles в Documents - чужая ссылка (другой лаунчер): тогда профили не переключаем и не трогаем.
    public bool IsShared { get; private set; }

    public ProfileService() : this(
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "NetBat2142", "Profiles"),
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "Battlefield 2142", "Profiles")) { }

    public ProfileService(string storagePath, string livePath)
    {
        StoragePath = storagePath;
        ActiveProfilesPath = Path.Combine(storagePath, "Active");
        LivePath = livePath;
    }

    private const string DefaultGlobal = """
GlobalSettings.setDefaultUser ""
GlobalSettings.setLastOnlineUser ""
GlobalSettings.setEncryptedLogin ""
GlobalSettings.setNamePrefix ""
""";

    private const string DefaultProfile = """
LocalProfile.setName "Default"
LocalProfile.setGamespyNick ""
LocalProfile.setEAOnlineMasterAccount ""
LocalProfile.setEAOnlineSubAccount ""
LocalProfile.setTotalPlayedTime 0
LocalProfile.setNumTimesLoggedIn 0
LocalProfile.setRank 0
LocalProfile.setCareerPoints 0
LocalProfile.setLastBaseUpdate 0
LocalProfile.setCurrentProfileHeavyArmor 0 0 0
LocalProfile.setCurrentProfileKitSetting 0 0 0 0
LocalProfile.setCurrentProfileKitSetting 0 0 1 0
LocalProfile.setCurrentProfileKitSetting 0 0 2 0
LocalProfile.setCurrentProfileKitSetting 0 0 3 0
LocalProfile.setCurrentProfileHeavyArmor 0 1 0
LocalProfile.setCurrentProfileKitSetting 0 1 0 0
LocalProfile.setCurrentProfileKitSetting 0 1 1 0
LocalProfile.setCurrentProfileKitSetting 0 1 2 0
LocalProfile.setCurrentProfileKitSetting 0 1 3 0
LocalProfile.setCurrentProfileHeavyArmor 0 2 0
LocalProfile.setCurrentProfileKitSetting 0 2 0 0
LocalProfile.setCurrentProfileKitSetting 0 2 1 0
LocalProfile.setCurrentProfileKitSetting 0 2 2 0
LocalProfile.setCurrentProfileKitSetting 0 2 3 0
LocalProfile.setCurrentProfileHeavyArmor 0 3 0
LocalProfile.setCurrentProfileKitSetting 0 3 0 0
LocalProfile.setCurrentProfileKitSetting 0 3 1 0
LocalProfile.setCurrentProfileKitSetting 0 3 2 0
LocalProfile.setCurrentProfileKitSetting 0 3 3 0
LocalProfile.setCurrentProfileHeavyArmor 1 0 0
LocalProfile.setCurrentProfileKitSetting 1 0 0 0
LocalProfile.setCurrentProfileKitSetting 1 0 1 0
LocalProfile.setCurrentProfileKitSetting 1 0 2 0
LocalProfile.setCurrentProfileKitSetting 1 0 3 0
LocalProfile.setCurrentProfileHeavyArmor 1 1 0
LocalProfile.setCurrentProfileKitSetting 1 1 0 0
LocalProfile.setCurrentProfileKitSetting 1 1 1 0
LocalProfile.setCurrentProfileKitSetting 1 1 2 0
LocalProfile.setCurrentProfileKitSetting 1 1 3 0
LocalProfile.setCurrentProfileHeavyArmor 1 2 0
LocalProfile.setCurrentProfileKitSetting 1 2 0 0
LocalProfile.setCurrentProfileKitSetting 1 2 1 0
LocalProfile.setCurrentProfileKitSetting 1 2 2 0
LocalProfile.setCurrentProfileKitSetting 1 2 3 0
LocalProfile.setCurrentProfileHeavyArmor 1 3 0
LocalProfile.setCurrentProfileKitSetting 1 3 0 0
LocalProfile.setCurrentProfileKitSetting 1 3 1 0
LocalProfile.setCurrentProfileKitSetting 1 3 2 0
LocalProfile.setCurrentProfileKitSetting 1 3 3 0
""";

    internal const string FallbackVideo = """
VideoSettings.setTerrainQuality 3
VideoSettings.setGeometryQuality 3
VideoSettings.setLightingQuality 3
VideoSettings.setDynamicLightingQuality 3
VideoSettings.setDynamicShadowsQuality 3
VideoSettings.setEffectsQuality 3
VideoSettings.setTextureQuality 3
VideoSettings.setTextureFilteringQuality 3
VideoSettings.setResolution 1920x1080@60Hz
VideoSettings.setAntialiasing 4Samples
VideoSettings.setViewDistanceScale 1
VideoSettings.setUseBloom 1
VideoSettings.setVideoOptionScheme 3
""";

    internal const string FallbackAudio = """
AudioSettings.setVoipEnabled 1
AudioSettings.setVoipPlaybackVolume 1
AudioSettings.setVoipCaptureVolume 1
AudioSettings.setVoipCaptureThreshold 1
AudioSettings.setVoipBoostEnabled 1
AudioSettings.setVoipUsePushToTalk 1
AudioSettings.setProvider "software"
AudioSettings.setSoundQuality "High"
AudioSettings.setEffectsVolume 1
AudioSettings.setMusicVolume 1
AudioSettings.setHelpVoiceVolume 0
AudioSettings.setEnglishOnlyVoices 0
AudioSettings.setEnableEAX 1
""";

    private const string FallbackServerSettings = """
sv.serverName "Battlefield 2142"
sv.password ""
sv.internet 0
sv.bandwidthChoke 0
sv.serverIP ""
sv.serverPort 17567
sv.welcomeMessage ""
sv.punkBuster 0
sv.allowFreeCam 0
sv.allowExternalViews 1
sv.allowNoseCam 1
sv.hitIndicator 1
sv.maxPlayers 64
sv.numPlayersNeededToStart 1
sv.notEnoughPlayersRestartDelay 15
sv.startDelay 15
sv.endDelay 15
sv.spawnTime 15
sv.manDownTime 15
sv.endOfRoundDelay 3
sv.ticketRatio 100
sv.roundsPerMap 3
sv.timeLimit 0
sv.scoreLimit 0
sv.soldierFriendlyFire 100
sv.vehicleFriendlyFire 100
sv.soldierSplashFriendlyFire 100
sv.vehicleSplashFriendlyFire 100
sv.tkPunishEnabled 1
sv.tkNumPunishToKick 3
sv.tkPunishByDefault 0
sv.votingEnabled 1
sv.voteTime 90
sv.minPlayersForVoting 2
sv.gameSpyPort 29900
sv.allowNATNegotiation 0
sv.interfaceIP 
sv.autoRecord 0
sv.demoIndexURL "http://"
sv.demoDownloadURL "http://"
sv.autoDemoHook "adminutils/demo/rotate_demo.exe"
sv.demoQuality 1
sv.adminScript "default"
sv.timeBeforeRestartMap 30
sv.autoBalanceTeam 0
sv.teamRatioPercent 100
sv.voipEnabled 1
sv.voipQuality 5
sv.voipServerRemote 0
sv.voipServerRemoteIP 
sv.voipServerPort 55125
sv.voipBFClientPort 55123
sv.voipBFServerPort 55124
sv.voipSharedPassword 
sv.useGlobalRank 1
sv.useGlobalUnlocks 1
sv.minUnlockLevel 0
sv.maxUnlockLevel -1
sv.sponsorText ""
sv.sponsorLogoURL ""
sv.communityLogoURL ""
sv.customMapURL ""
sv.radioSpamInterval 6
sv.radioMaxSpamFlagCount 6
sv.radioBlockedDurationTime 30
sv.numReservedSlots 0
sv.maxRank 0
sv.friendlyFireWithMines 40
sv.botSkill 0.5
sv.allowSpectators 0
sv.allowTitanMovement 1
""";

    private const string OriginalClientId = "original";


    public Task SwitchAsync(string currentClientId, string targetClientId) => Task.Run(() => Switch(currentClientId, targetClientId));

    public static string GetActiveProfilesPath() => new ProfileService().PrepareLive();


    private void Switch(string currentClientId, string targetClientId)
    {
        ValidateClientId(currentClientId);
        ValidateClientId(targetClientId);

        PrepareLive();

        if (IsShared)
        {
            Logger.Warning("Profile switch skipped: Profiles folder is shared with another launcher.");
            return;
        }

        SaveSnapshot(GetClientPath(currentClientId));

        if (currentClientId.Equals(targetClientId, StringComparison.OrdinalIgnoreCase))
            return;

        string targetPath = GetClientPath(targetClientId);

        if (!Directory.Exists(targetPath))
        {
            string originalPath = GetClientPath(OriginalClientId);
            string sourcePath = Directory.Exists(originalPath)
                ? originalPath
                : GetClientPath(currentClientId);

            CopyDirectory(sourcePath, targetPath);
            ResetAccountData(targetPath);
            EnsureGeneratedFiles(targetPath);

            Logger.Info($"Initial profile created for client '{targetClientId}' from '{Path.GetFileName(sourcePath)}'");
        }

        RestoreSnapshot(targetPath);
        EnsureGeneratedFiles(LivePath);

        Logger.Info($"Profiles switched: '{currentClientId}' -> '{targetClientId}'");
    }


    public string PrepareLive()
    {
        Directory.CreateDirectory(StoragePath);
        IsShared = false;

        string? link = GetLinkTarget(LivePath);

        if (link != null && !SamePath(link, ActiveProfilesPath))
        {
            IsShared = true;
            Logger.Warning($"Profiles folder '{LivePath}' is a link to '{link}' (another launcher?). Per-client profile switching is disabled.");
            return LivePath;
        }

        if (link != null)
        {
            Logger.Info("Migrating legacy Profiles junction to a regular folder.");

            string temp = LivePath + ".nbl-migrate-" + Guid.NewGuid().ToString("N");

            try
            {
                if (Directory.Exists(ActiveProfilesPath)) CopyDirectory(ActiveProfilesPath, temp);
                else Directory.CreateDirectory(temp);

                Directory.Delete(LivePath, false);
                Move(temp, LivePath);
            }
            finally
            {
                if (Directory.Exists(temp)) DeleteDirectory(temp);
            }
        }
        else if (!Directory.Exists(LivePath))
        {
            Directory.CreateDirectory(LivePath);
            if (Directory.Exists(ActiveProfilesPath)) CopyDirectory(ActiveProfilesPath, LivePath);
        }

        EnsureGeneratedFiles(LivePath);
        return LivePath;
    }

    // Не null только для настоящей ссылки (junction/symlink). У заглушек OneDrive атрибут ReparsePoint есть, а LinkTarget равен null.
    private static string? GetLinkTarget(string path)
    {
        try { return new DirectoryInfo(path).LinkTarget; }
        catch { return null; }
    }

    private static bool SamePath(string a, string b)
    {
        static string Norm(string p) => Path.GetFullPath(p.StartsWith(@"\??\") ? p[4..] : p).TrimEnd('\\');
        return string.Equals(Norm(a), Norm(b), StringComparison.OrdinalIgnoreCase);
    }

    // OneDrive и антивирусы могут на мгновение держать файлы и папки.
    private static void Retry(Action action)
    {
        for (int attempt = 1; ; attempt++)
        {
            try { action(); return; }
            catch (Exception ex) when (attempt < 5 && ex is (IOException or UnauthorizedAccessException)) { Thread.Sleep(200 * attempt); }
        }
    }

    private static void Move(string source, string destination) => Retry(() => Directory.Move(source, destination));

    private static void ResetAccountData(string root)
    {
        string global = Path.Combine(root, "Global.con");

        Directory.CreateDirectory(root);

        File.WriteAllText(global, DefaultGlobal + Environment.NewLine);

        Logger.Info($"Account data reset: '{root}'");
    }

    private string GetClientPath(string clientId) => Path.Combine(StoragePath, clientId);

    private static void ValidateClientId(string clientId)
    {
        if (string.IsNullOrWhiteSpace(clientId) ||
            clientId is "." or ".." ||
            clientId.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 ||
            clientId.Contains('/') || clientId.Contains('\\'))
            throw new ArgumentException("Недопустимый ID клиента.", nameof(clientId));
    }

    private static void EnsureGeneratedFiles(string root)
    {
        EnsureConfig(root, "Global.con", DefaultGlobal);

        // Global.con leaves the default user empty, so the game loads Default and shows "Unable to open current profile" without Profile.con.
        string fallback = Path.Combine(root, "Default");
        EnsureConfig(fallback, "Profile.con", DefaultProfile);
        EnsureConfig(fallback, "Video.con", FallbackVideo);
        EnsureConfig(fallback, "Audio.con", FallbackAudio);
        EnsureConfig(fallback, "ServerSettings.con", FallbackServerSettings);
    }

    private static void EnsureConfig(string directory, string fileName, string content)
    {
        string path = Path.Combine(directory, fileName);
        if (File.Exists(path))
            return;

        Directory.CreateDirectory(directory);
        File.WriteAllText(path, content.Length == 0 ? string.Empty : content + Environment.NewLine);
        Logger.Info($"Config created: '{path}'");
    }


    private void SaveSnapshot(string destination)
    {
        string temp = destination + ".tmp-" + Guid.NewGuid().ToString("N");
        string old = destination + ".old-" + Guid.NewGuid().ToString("N");

        try
        {
            CopyDirectory(LivePath, temp);

            if (Directory.Exists(destination))
                Move(destination, old);

            try
            {
                Move(temp, destination);
            }
            catch
            {
                if (!Directory.Exists(destination) && Directory.Exists(old))
                    Move(old, destination);

                throw;
            }

            if (Directory.Exists(old))
                DeleteDirectory(old);
        }
        finally
        {
            if (Directory.Exists(temp))
                DeleteDirectory(temp);
        }
    }

    private void RestoreSnapshot(string source)
    {
        string temp = LivePath + ".nbl-temp-" + Guid.NewGuid().ToString("N");
        string old = LivePath + ".nbl-old-" + Guid.NewGuid().ToString("N");

        try
        {
            CopyDirectory(source, temp);

            if (Directory.Exists(LivePath))
                Move(LivePath, old);

            try
            {
                Move(temp, LivePath);
            }
            catch
            {
                if (!Directory.Exists(LivePath) && Directory.Exists(old))
                    Move(old, LivePath);

                throw;
            }

            if (Directory.Exists(old))
                DeleteDirectory(old);
        }
        finally
        {
            if (Directory.Exists(temp))
                DeleteDirectory(temp);
        }
    }

    private static void CopyDirectory(string source, string destination)
    {
        Directory.CreateDirectory(destination);

        foreach (string dir in Directory.GetDirectories(source))
        {
            CopyDirectory(
                dir,
                Path.Combine(destination, Path.GetFileName(dir)));
        }

        foreach (string file in Directory.GetFiles(source))
        {
            string target = Path.Combine(
                destination,
                Path.GetFileName(file));

            File.Copy(file, target, true);

            File.SetAttributes(target, File.GetAttributes(file));
        }
    }

    private static void DeleteDirectory(string path)
    {
        if (!Directory.Exists(path))
            return;

        try
        {
            foreach (string file in Directory.GetFiles(path))
            {
                try
                {
                    FileAttributes attributes = File.GetAttributes(file);

                    if ((attributes & FileAttributes.ReadOnly) != 0)
                    {
                        Logger.Warning(
                            $"Skipped read-only file: '{file}'");

                        continue;
                    }

                    File.Delete(file);
                }
                catch (Exception ex)
                {
                    Logger.Warning(
                        $"Failed to delete file '{file}': {ex.Message}");
                }
            }

            foreach (string dir in Directory.GetDirectories(path))
            {
                DeleteDirectory(dir);
            }

            // Удаляем папку только если она опустела.
            try
            {
                Directory.Delete(path, false);
            }
            catch (Exception ex)
            {
                Logger.Warning(
                    $"Failed to delete directory '{path}': {ex.Message}");
            }
        }
        catch (Exception ex)
        {
            Logger.Warning(
                $"Directory cleanup failed '{path}': {ex.Message}");
        }
    }
}


using System.IO;

namespace NBL.Services;

public static class AudioSettingsPath
{
    public static string GetPath()
    {
        string audioPath = Path.Combine(
            ProfileSettingsSync.FindPlayerProfile(ProfileService.GetActiveProfilesPath()),
            "Audio.con");

        if (!File.Exists(audioPath))
            throw new FileNotFoundException("Audio.con не найден.", audioPath);

        return audioPath;
    }
}

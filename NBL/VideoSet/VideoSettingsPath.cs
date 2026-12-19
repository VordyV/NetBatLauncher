using System.IO;
namespace NBL.Services;
public static class VideoSettingsPath
{
    public static string GetPath()
    {
        string videoPath = Path.Combine(
            ProfileSettingsSync.FindPlayerProfile(ProfileService.GetActiveProfilesPath()),
            "Video.con");

        if (!File.Exists(videoPath))
            throw new FileNotFoundException("BF2142 profile Video.con was not found.", videoPath);

        return videoPath;
    }
}

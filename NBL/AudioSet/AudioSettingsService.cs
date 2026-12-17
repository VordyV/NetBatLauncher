using NBL.Models;
using System;
using System.Globalization;
using System.IO;
using System.Collections.Generic;
using System.Linq;

namespace NBL.Services;

public class AudioSettingsService
{
    private readonly string Path;

    public AudioSettingsService(string path)
    {
        this.Path = path;
    }

    public GameAudioSettings Load() => Parse(File.ReadAllLines(this.Path));

    public void Save(GameAudioSettings settings) =>
        File.WriteAllLines(this.Path, Apply(File.ReadAllLines(this.Path), settings));

    public static GameAudioSettings Parse(IEnumerable<string> lines)
    {
        GameAudioSettings settings = new();

        foreach (string line in lines)
        {
            string trimmed = line.Trim();

            if (trimmed.StartsWith("AudioSettings.setVoipEnabled"))
                settings.VoipEnabled = GetBool(trimmed);
            else if (trimmed.StartsWith("AudioSettings.setVoipPlaybackVolume"))
                settings.VoipPlaybackVolume = GetFloat(trimmed);
            else if (trimmed.StartsWith("AudioSettings.setVoipCaptureVolume"))
                settings.VoipCaptureVolume = GetFloat(trimmed);
            else if (trimmed.StartsWith("AudioSettings.setVoipCaptureThreshold"))
                settings.VoipCaptureThreshold = GetFloat(trimmed);
            else if (trimmed.StartsWith("AudioSettings.setVoipBoostEnabled"))
                settings.VoipBoostEnabled = GetBool(trimmed);
            else if (trimmed.StartsWith("AudioSettings.setVoipUsePushToTalk"))
                settings.VoipUsePushToTalk = GetBool(trimmed);
            else if (trimmed.StartsWith("AudioSettings.setProvider"))
                settings.Provider = GetString(trimmed);
            else if (trimmed.StartsWith("AudioSettings.setSoundQuality"))
                settings.SoundQuality = GetString(trimmed);
            else if (trimmed.StartsWith("AudioSettings.setEffectsVolume"))
                settings.EffectsVolume = GetFloat(trimmed);
            else if (trimmed.StartsWith("AudioSettings.setMusicVolume"))
                settings.MusicVolume = GetFloat(trimmed);
            else if (trimmed.StartsWith("AudioSettings.setHelpVoiceVolume"))
                settings.VoiceVolume = GetFloat(trimmed);
            else if (trimmed.StartsWith("AudioSettings.setEnglishOnlyVoices"))
                settings.EnglishOnlyVoices = GetBool(trimmed);
            else if (trimmed.StartsWith("AudioSettings.setEnableEAX"))
                settings.EnableEAX = GetBool(trimmed);
        }

        return settings;
    }

    public static string[] Apply(IEnumerable<string> lines, GameAudioSettings settings)
    {
        List<string> result = lines.ToList();

        SetLine(result, "AudioSettings.setVoipEnabled", settings.VoipEnabled ? "1" : "0");
        SetLine(result, "AudioSettings.setVoipPlaybackVolume", FormatFloat(settings.VoipPlaybackVolume));
        SetLine(result, "AudioSettings.setVoipCaptureVolume", FormatFloat(settings.VoipCaptureVolume));
        SetLine(result, "AudioSettings.setVoipCaptureThreshold", FormatFloat(settings.VoipCaptureThreshold));
        SetLine(result, "AudioSettings.setVoipBoostEnabled", settings.VoipBoostEnabled ? "1" : "0");
        SetLine(result, "AudioSettings.setVoipUsePushToTalk", settings.VoipUsePushToTalk ? "1" : "0");
        SetLine(result, "AudioSettings.setProvider", $"\"{settings.Provider}\"");
        SetLine(result, "AudioSettings.setSoundQuality", $"\"{settings.SoundQuality}\"");
        SetLine(result, "AudioSettings.setEffectsVolume", FormatFloat(settings.EffectsVolume));
        SetLine(result, "AudioSettings.setMusicVolume", FormatFloat(settings.MusicVolume));
        SetLine(result, "AudioSettings.setHelpVoiceVolume", FormatFloat(settings.VoiceVolume));
        SetLine(result, "AudioSettings.setEnglishOnlyVoices", settings.EnglishOnlyVoices ? "1" : "0");
        SetLine(result, "AudioSettings.setEnableEAX", settings.EnableEAX ? "1" : "0");

        return result.ToArray();
    }

    private static void SetLine(List<string> lines, string settingName, string value)
    {
        string prefix = $"{settingName} ";

        for (int i = 0; i < lines.Count; i++)
        {
            if (lines[i].TrimStart().StartsWith(prefix, StringComparison.Ordinal))
            {
                lines[i] = prefix + value;
                return;
            }
        }

        lines.Add(prefix + value);
    }

    private static bool GetBool(string line)
    {
        return GetValue(line) == "1";
    }

    private static float GetFloat(string line)
    {
        return float.Parse(
            GetValue(line),
            CultureInfo.InvariantCulture);
    }

    private static string GetString(string line)
    {
        return GetValue(line).Trim('"');
    }

    private static string GetValue(string line)
    {
        int index = line.IndexOf(' ');

        if (index < 0)
            return string.Empty;

        return line[(index + 1)..].Trim();
    }

    private static string FormatFloat(float value)
    {
        return value.ToString(
            "0.######",
            CultureInfo.InvariantCulture);
    }
}
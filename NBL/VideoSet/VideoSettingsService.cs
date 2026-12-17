using System.Globalization;
using System.Linq;
using System.Text.RegularExpressions;
using NBL.Models;
namespace NBL.Services;
public class VideoSettingsService
{
    // 0-2 are the game's Low/Medium/High presets, 3 means custom values.
    private const int CustomOptionScheme = 3;

    private readonly string _videoConfigPath;
    public VideoSettingsService(string videoConfigPath)
    {
        _videoConfigPath = videoConfigPath;
    }
    public GameVideoSettings Load()
    {
        if (!File.Exists(_videoConfigPath))
            return new GameVideoSettings();
        return Parse(File.ReadAllLines(_videoConfigPath));
    }
    public void Save(GameVideoSettings settings)
    {
        if (!File.Exists(_videoConfigPath))
            return;
        File.WriteAllLines(
            _videoConfigPath,
            Apply(File.ReadAllLines(_videoConfigPath), settings));
    }
    public static GameVideoSettings Parse(IEnumerable<string> lines)
    {
        var settings = new GameVideoSettings();
        foreach (string line in lines)
        {
            string[] parts = line.Split(' ', 2);
            if (parts.Length != 2)
                continue;
            string name = parts[0];
            string value = parts[1].Trim();
            switch (name)
            {
                case "VideoSettings.setResolution":
                    ParseResolution(value, settings);
                    break;
                case "VideoSettings.setTerrainQuality":
                    settings.TerrainQuality =
                        ParseInt(value, settings.TerrainQuality);
                    break;
                case "VideoSettings.setGeometryQuality":
                    settings.GeometryQuality =
                        ParseInt(value, settings.GeometryQuality);
                    break;
                case "VideoSettings.setLightingQuality":
                    settings.LightingQuality =
                        ParseInt(value, settings.LightingQuality);
                    break;
                case "VideoSettings.setDynamicLightingQuality":
                    settings.DynamicLightingQuality =
                        ParseInt(value, settings.DynamicLightingQuality);
                    break;
                case "VideoSettings.setDynamicShadowsQuality":
                    settings.DynamicShadowsQuality =
                        ParseInt(value, settings.DynamicShadowsQuality);
                    break;
                case "VideoSettings.setEffectsQuality":
                    settings.EffectsQuality =
                        ParseInt(value, settings.EffectsQuality);
                    break;
                case "VideoSettings.setTextureQuality":
                    settings.TextureQuality =
                        ParseInt(value, settings.TextureQuality);
                    break;
                case "VideoSettings.setTextureFilteringQuality":
                    settings.TextureFilteringQuality =
                        ParseInt(value, settings.TextureFilteringQuality);
                    break;
                case "VideoSettings.setAntialiasing":
                    settings.AntialiasingSamples =
                        ParseAntialiasing(value);
                    break;
                case "VideoSettings.setViewDistanceScale":
                    settings.ViewDistanceScale =
                        ParseFloat(
                            value,
                            settings.ViewDistanceScale);
                    break;
                case "VideoSettings.setUseBloom":
                    settings.UseBloom =
                        value == "1";
                    break;
            }
        }
        return settings;
    }
    public static string[] Apply(IEnumerable<string> lines, GameVideoSettings settings)
    {
        List<string> result = lines.ToList();
        SetLine(
            result,
            "VideoSettings.setResolution",
            $"{settings.ResolutionWidth}x" +
            $"{settings.ResolutionHeight}@" +
            $"{settings.RefreshRate}Hz");
        SetLine(
            result,
            "VideoSettings.setTerrainQuality",
            settings.TerrainQuality.ToString());
        SetLine(
            result,
            "VideoSettings.setGeometryQuality",
            settings.GeometryQuality.ToString());
        SetLine(
            result,
            "VideoSettings.setLightingQuality",
            settings.LightingQuality.ToString());
        SetLine(
            result,
            "VideoSettings.setDynamicLightingQuality",
            settings.DynamicLightingQuality.ToString());
        SetLine(
            result,
            "VideoSettings.setDynamicShadowsQuality",
            settings.DynamicShadowsQuality.ToString());
        SetLine(
            result,
            "VideoSettings.setEffectsQuality",
            settings.EffectsQuality.ToString());
        SetLine(
            result,
            "VideoSettings.setTextureQuality",
            settings.TextureQuality.ToString());
        SetLine(
            result,
            "VideoSettings.setTextureFilteringQuality",
            settings.TextureFilteringQuality.ToString());
        SetLine(result,
    "VideoSettings.setAntialiasing",
    settings.AntialiasingSamples switch
    {
        2 => "2Samples",
        4 => "4Samples",
        8 => "8Samples",
        _ => "Off"
    });
        SetLine(
            result,
            "VideoSettings.setViewDistanceScale",
            settings.ViewDistanceScale.ToString(
                CultureInfo.InvariantCulture));
        SetLine(
            result,
            "VideoSettings.setUseBloom",
            settings.UseBloom ? "1" : "0");
        SetLine(
            result,
            "VideoSettings.setVideoOptionScheme",
            CustomOptionScheme.ToString());
        return result.ToArray();
    }
    private static void SetLine(
        List<string> lines,
        string settingName,
        string value)
    {
        string prefix =
            $"{settingName} ";
        for (int i = 0; i < lines.Count; i++)
        {
            if (lines[i].StartsWith(
                    prefix,
                    StringComparison.OrdinalIgnoreCase))
            {
                lines[i] =
                    $"{prefix}{value}";
                return;
            }
        }
        lines.Add($"{prefix}{value}");
    }
    private static void ParseResolution(
        string value,
        GameVideoSettings settings)
    {
        Match match =
            Regex.Match(
                value,
                @"^(\d+)x(\d+)@(\d+)Hz$");
        if (!match.Success)
            return;
        settings.ResolutionWidth =
            int.Parse(match.Groups[1].Value);
        settings.ResolutionHeight =
            int.Parse(match.Groups[2].Value);
        settings.RefreshRate =
            int.Parse(match.Groups[3].Value);
        settings.HasSavedResolution = true;
    }
    private static int ParseAntialiasing(
        string value)
    {
        Match match =
            Regex.Match(
                value,
                @"^(\d+)Samples$");
        if (!match.Success)
            return 0;
        return int.Parse(
            match.Groups[1].Value);
    }
    private static int ParseInt(
        string value,
        int defaultValue)
    {
        return int.TryParse(
            value,
            out int result)
                ? result
                : defaultValue;
    }
    private static float ParseFloat(
        string value,
        float defaultValue)
    {
        return float.TryParse(
            value,
            NumberStyles.Float,
            CultureInfo.InvariantCulture,
            out float result)
                ? result
                : defaultValue;
    }
}
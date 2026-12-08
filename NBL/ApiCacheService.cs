
using System.Text.Json;

namespace NBL.Services;

public static class ApiCacheService
{
    private static readonly string CacheDirectory = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "NetBat2142",
        "Cache");

    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNameCaseInsensitive = true,
        WriteIndented = true
    };

    public static async Task SaveAsync<T>(
        string fileName,
        T data,
        CancellationToken token = default)
    {
        Directory.CreateDirectory(CacheDirectory);

        string path = GetPath(fileName);
        string tempPath = path + ".tmp";

        string json = JsonSerializer.Serialize(data, JsonOptions);

        await File.WriteAllTextAsync(tempPath, json, token);
        File.Move(tempPath, path, true);
    }

    public static async Task<T?> LoadAsync<T>(
        string fileName,
        CancellationToken token = default)
    {
        string path = GetPath(fileName);

        if (!File.Exists(path))
            return default;

        string json = await File.ReadAllTextAsync(path, token);

        return JsonSerializer.Deserialize<T>(json, JsonOptions);
    }

    private static string GetPath(string fileName)
    {
        string safeName = Path.GetFileName(fileName);

        if (string.IsNullOrWhiteSpace(safeName))
            throw new ArgumentException("Invalid cache filename.");

        return Path.Combine(CacheDirectory, safeName);
    }
}

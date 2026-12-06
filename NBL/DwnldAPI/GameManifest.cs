using System.Text.Json.Serialization;

namespace NBL.Services;

public class GameManifest
{
    [JsonPropertyName("ident")]
    public string Ident { get; set; } = string.Empty;

    [JsonPropertyName("size")]
    public long Size { get; set; }

    [JsonPropertyName("files")]
    public List<GameManifestFile> Files { get; set; } = new();

    [JsonPropertyName("session_id")]
    public string? SessionId { get; set; }

}

public class GameManifestFile
{
    [JsonPropertyName("checksum_sha256")]
    public string ChecksumSha256 { get; set; } = string.Empty;

    [JsonPropertyName("url")]
    public string Url { get; set; } = string.Empty;

    [JsonPropertyName("path")]
    public string Path { get; set; } = string.Empty;

    [JsonPropertyName("size")]
    public long Size { get; set; }
}

public class GameApiInfo
{
    [JsonPropertyName("ident")]
    public string Ident { get; set; } = string.Empty;

    [JsonPropertyName("name")]
    public string Name { get; set; } = string.Empty;

    [JsonPropertyName("short_name")]
    public string ShortName { get; set; } = string.Empty;

    [JsonPropertyName("files")]
    public bool Files { get; set; }

    [JsonPropertyName("default_mod_id")]
    public string? DefaultModId { get; set; }

    [JsonPropertyName("reference_client_id")]
    public string? ReferenceClientId { get; set; }

    [JsonPropertyName("default_maps")]
    public List<string> DefaultMaps { get; set; } = new();
}

public class GameMapsResponse
{
    [JsonPropertyName("maps")]
    public List<GameMapInfo> Maps { get; set; } = new();
}

public class GameMapInfo
{
    [JsonPropertyName("mapid")]
    public string MapId { get; set; } = string.Empty;

    [JsonPropertyName("name")]
    public string Name { get; set; } = string.Empty;

    [JsonPropertyName("files")]
    public bool Files { get; set; }

    [JsonPropertyName("default")]
    public bool Default { get; set; }
}

public class GameModsResponse
{
    [JsonPropertyName("mods")]
    public List<GameModInfo> Mods { get; set; } = new();
}

public class GameModInfo
{
    [JsonPropertyName("modid")]
    public string ModId { get; set; } = string.Empty;

    [JsonPropertyName("name")]
    public string Name { get; set; } = string.Empty;

    [JsonPropertyName("version")]
    public string Version { get; set; } = string.Empty;

    [JsonPropertyName("developer")]
    public string Developer { get; set; } = string.Empty;

    [JsonPropertyName("files")]
    public bool Files { get; set; }

    [JsonPropertyName("default")]
    public bool Default { get; set; }
}
using System.Text.Json.Serialization;

namespace NBLNet;

public class GameMap
{
    [JsonPropertyName("mapid")]
    public string Id { get; set; }
    [JsonPropertyName("name")]
    public string Name { get; set; }
    [JsonPropertyName("author")]
    public string Author { get; set; }
    [JsonPropertyName("version")]
    public string Version { get; set; }
    [JsonPropertyName("files")]
    public bool HasFiles { get; set; }
    [JsonPropertyName("default")]
    public bool HasDefault { get; set; }
    [JsonPropertyName("preview")]
    public string Preview { get; set; }
    [JsonPropertyName("tags")]
    public string[] Tags { get; set; }
    [JsonPropertyName("modes")]
    public GameMapMode[] Modes { get; set; }
}
using System.Text.Json.Serialization;

namespace NBLNet;

public class GameMapMode
{
    [JsonPropertyName("mode")]
    public string Mode { get; set; }
    [JsonPropertyName("sizes")]
    public SizeGameMapMode[] Sizes { get; set; }
}
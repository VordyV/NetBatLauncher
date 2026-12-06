using System.Text.Json.Serialization;

namespace NBLNet;

public class SizeGameMapMode
{
    [JsonPropertyName("size")]
    public ushort Size { get; set; }
    [JsonPropertyName("preview")]
    public string Preview { get; set; }
}
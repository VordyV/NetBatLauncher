using System.Text.Json.Serialization;

namespace NBLNet;

public class Notification
{
    [JsonPropertyName("text")]
    public string Text { get; set; }
    [JsonPropertyName("is_critical")]
    public Boolean IsCritical { get; set; }
    [JsonPropertyName("created_at")]
    public DateTime CreatedAt { get; set; }
    [JsonPropertyName("modified")]
    public DateTime Modified { get; set; }
}
using System.Text.Json.Serialization;

namespace NBLNet;

public class News
{
    [JsonPropertyName("id")]
    public string Id { get; set; }
    [JsonPropertyName("title")]
    public string Title { get; set; }
    [JsonPropertyName("text")]
    public string Text { get; set; }
    [JsonPropertyName("account_name")]
    public string Author { get; set; }
    [JsonPropertyName("created_at")]
    public DateTime CreatedAt { get; set; }
    [JsonPropertyName("modified")]
    public DateTime Modified { get; set; }
    [JsonPropertyName("image")]
    public string Image { get; set; }
}

using System.Net.NetworkInformation;
using System.Text.Json.Serialization;

namespace NBLNet;

public class GameClient
{
    [JsonPropertyName("ident")]
    public string Id { get; set; } = "";

    [JsonPropertyName("name")]
    public string Name { get; set; } = "";

    [JsonPropertyName("short_name")]
    public string ShortName { get; set; } = "";

    [JsonPropertyName("files")]
    public bool HasFiles { get; set; }

    [JsonPropertyName("reference")]
    public bool HasReference { get; set; }

    [JsonPropertyName("ms_address")]
    public string? MasterServerAddress { get; set; }

    public async Task<long> DetermineDelay()
    {
        if (string.IsNullOrWhiteSpace(MasterServerAddress))
            return -1;

        try
        {
            using Ping pingSender = new();
            PingReply reply = await pingSender.SendPingAsync(
                MasterServerAddress, 5000);

            return reply.Status == IPStatus.Success
                ? reply.RoundtripTime
                : -1;
        }
        catch
        {
            return -1;
        }
    }
}

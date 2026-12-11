using System.Diagnostics;
using System.Net;
using System.Text.Json.Serialization;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Text;
using System.Text.RegularExpressions;

namespace NBLNet;

public class GameClient
{
    [JsonPropertyName("ident")]
    public string Id { get; set; }
    [JsonPropertyName("name")]
    public string Name { get; set; }
    [JsonPropertyName("short_name")]
    public string ShortName { get; set; }
    [JsonPropertyName("files")]
    public bool HasFiles { get; set; }
    [JsonPropertyName("reference")]
    public bool HasReference { get; set; }
    [JsonPropertyName("ms_address")]
    public string? MasterServerAddress { get; set; }

    public async Task<long> DetermineDelay()
    {
        if (string.IsNullOrWhiteSpace(this.MasterServerAddress)) return -1;
        using Ping pingSender = new Ping();
        PingReply reply = await pingSender.SendPingAsync(this.MasterServerAddress, 5000);
        if (reply.Status != IPStatus.Success) return -1;
        return reply.RoundtripTime;
    }
    
    public async Task<ClientAvailability> DetermineAvailability()
    {
        ClientAvailability clientAvailability = ClientAvailability.Unavailable;
        try
        {
            await Task.Run(async () =>
            {
                UdpClient udpClient = new UdpClient(0);
            
                byte[] request = new byte[]{ 0x09, 0x00, 0x00, 0x00, 0x00, 0x73, 0x74, 0x65, 0x6c, 0x6c, 0x61, 0x00 };
                byte[] successResponce = new byte[]{ 0xfe, 0xfd, 0x09, 0x00, 0x00, 0x00, 0x00 };
                await udpClient.SendAsync(request, request.Length, this.MasterServerAddress, 27900);
            
                IPEndPoint remoteEndPoint = new IPEndPoint(IPAddress.Any, 0);
                byte[] receivedBytes = udpClient.Receive(ref remoteEndPoint);
                if (receivedBytes.AsSpan().SequenceEqual(successResponce)) clientAvailability = ClientAvailability.Available;
            }).WaitAsync(TimeSpan.FromSeconds(5));
        }
        catch (Exception e)
        {
            clientAvailability = ClientAvailability.DidNotRespond;
        }

        return clientAvailability;
    }
}
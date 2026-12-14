using System.Diagnostics;
using System.Net;
using System.Text.Json.Serialization;
using System.Net.Sockets;
using System.Text;
using System.Text.RegularExpressions;

namespace NBLNet;

public class GameClient
{
    private const int AvailabilityPort = 27900;
    private static readonly TimeSpan DelayTimeout = TimeSpan.FromSeconds(5);
    private static readonly byte[] AvailabilityRequest = [0x09, 0x00, 0x00, 0x00, 0x00, .. "stella"u8, 0x00];
    private static readonly byte[] AvailabilityReplyHeader = [0xFE, 0xFD, 0x09];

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

    public async Task<TimeSpan?> DetermineDelay()
    {
        if (string.IsNullOrWhiteSpace(this.MasterServerAddress)) return null;

        using Socket socket = new Socket(SocketType.Dgram, ProtocolType.Udp);
        using CancellationTokenSource cts = new CancellationTokenSource(DelayTimeout);
        byte[] reply = new byte[64];

        try
        {
            await socket.ConnectAsync(this.MasterServerAddress, AvailabilityPort, cts.Token);
            long start = Stopwatch.GetTimestamp();
            await socket.SendAsync(AvailabilityRequest, SocketFlags.None, cts.Token);
            int received = await socket.ReceiveAsync(reply, SocketFlags.None, cts.Token);
            TimeSpan elapsed = Stopwatch.GetElapsedTime(start);

            return reply.AsSpan(0, received).StartsWith(AvailabilityReplyHeader) ? elapsed : null;
        }
        catch (Exception e) when (e is SocketException or OperationCanceledException)
        {
            return null;
        }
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
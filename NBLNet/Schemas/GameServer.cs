using System.Diagnostics;
using System.Net.Sockets;
using System.Text.Json.Serialization;
using OpenGSQ.Protocols;
using OpenGSQ.Responses.GameSpy2;

namespace NBLNet;

public class GameServer
{
    private static readonly byte[] ChallengeRequest = [0xFE, 0xFD, 0x09, 0x04, 0x05, 0x06, 0x07];

    [JsonPropertyName("address")]
    public string Address { get; set; }
    [JsonPropertyName("query_port")]
    public ushort QueryPort { get; set; }
    [JsonPropertyName("name")]
    public string? Name { get; set; }

    public Status? Status;

    [JsonIgnore]
    public TimeSpan? Ping { get; private set; }

    public async Task<bool> LoadData(int timeout = 3000)
    {
        try
        {
            GameSpy4 query = new GameSpy4(this.Address, this.QueryPort, timeout: timeout);
            this.Status = await query.GetStatus();
        }
        catch (Exception)
        {
            return false;
        }

        this.Ping = await MeasurePingAsync(TimeSpan.FromMilliseconds(timeout));
        return true;
    }

    private async Task<TimeSpan?> MeasurePingAsync(TimeSpan timeout)
    {
        using Socket socket = new Socket(SocketType.Dgram, ProtocolType.Udp);
        using CancellationTokenSource cts = new CancellationTokenSource(timeout);
        byte[] reply = new byte[64];

        try
        {
            await socket.ConnectAsync(this.Address, this.QueryPort, cts.Token);
            long start = Stopwatch.GetTimestamp();
            await socket.SendAsync(ChallengeRequest, SocketFlags.None, cts.Token);
            int received = await socket.ReceiveAsync(reply, SocketFlags.None, cts.Token);
            TimeSpan elapsed = Stopwatch.GetElapsedTime(start);

            return received > 0 && reply[0] == 0x09 ? elapsed : null;
        }
        catch (Exception e) when (e is SocketException or OperationCanceledException)
        {
            return null;
        }
    }
}
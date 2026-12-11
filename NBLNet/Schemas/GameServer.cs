using System.Diagnostics;
using System.Net.Sockets;
using System.Text.Json.Serialization;
using OpenGSQ.Protocols;
using OpenGSQ.Responses.GameSpy2;

namespace NBLNet;

public class GameServer
{
    [JsonPropertyName("address")]
    public string Address { get; set; }
    [JsonPropertyName("query_port")]
    public ushort QueryPort { get; set; }
    [JsonPropertyName("name")]
    public string? Name { get; set; }

    public Status? Status;
    public long? Ping;

    public async Task<bool> LoadData(int timeout = 3000)
    {
        Task<long?> ping = MeasurePing(timeout);
        try
        {
            GameSpy4 query = new GameSpy4(this.Address, this.QueryPort, timeout: timeout);
            this.Status = await query.GetStatus();
            this.Ping = await ping;
            return true;
        }
        catch (Exception)
        {
            return false;
        }
    }

    private async Task<long?> MeasurePing(int timeout)
    {
        try
        {
            using UdpClient udp = new UdpClient();
            udp.Connect(this.Address, this.QueryPort);
            using CancellationTokenSource cts = new CancellationTokenSource(timeout);

            byte[] request = { 0xFE, 0xFD, 0x09, 0x04, 0x05, 0x06, 0x07 };
            Stopwatch stopwatch = Stopwatch.StartNew();
            await udp.SendAsync(request, cts.Token);
            UdpReceiveResult reply = await udp.ReceiveAsync(cts.Token);
            stopwatch.Stop();

            return reply.Buffer.Length > 0 && reply.Buffer[0] == 0x09 ? stopwatch.ElapsedMilliseconds : null;
        }
        catch (Exception)
        {
            return null;
        }
    }
}
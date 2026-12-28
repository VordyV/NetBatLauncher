
using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.Primitives;
using Avalonia.Interactivity;
using Avalonia.Media;
using Avalonia.Threading;
using NBL;
using System.IO;
using NBL.Services;
using NBLApp.Controls;
using NBLApp.Forms;
using NBLApp.Localization;
using NBLNet;
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading.Tasks;
using Avalonia.Controls.Notifications;
using Avalonia.Layout;
using TheArtOfDev.HtmlRenderer.Avalonia;
using Ursa.Controls;
using Game = NBL.Game;

namespace NBLApp.Views;

public partial class MainView : View
{
    protected ViewPresenter<Launcher>? Pages;
    protected Game Game;
    protected Launcher Launcher;
    protected bool isLoaded = false;
    protected bool isUpdatingClients = false;
    private bool isInitializing = false;
    private bool isSyncingClients;
    private bool clientSyncFailed;
    private GameMod[] availableMods = [];
    private GameMod? selectedMod;
    private readonly HashSet<string> installedModIds = new(StringComparer.OrdinalIgnoreCase);
    private bool isUpdatingMods;

    public MainView()
    {
        InitializeComponent();
    }

    public MainView(Launcher launcher, ViewPresenter<Launcher> viewPresenter, object? arg) : base(launcher, viewPresenter, arg)
    {
        Launcher = launcher;
        Game = launcher.GetGame((string)arg);

        Pages = new ViewPresenter<Launcher>(arg: Launcher, new()
        {
            { "general", (l, vp, arg) => new MainGeneralView(l, vp, arg) },
            { "maps", (l, vp, arg) => new MainMapsView(l, vp, arg) },
            { "news", (l, vp, arg) => new MainNewsView(l, vp, arg) }
        });

        InitializeComponent();

        Loaded += async (_, _) => await Safe.RunAsync(OnLoaded, nameof(OnLoaded));
        Game.OnChangeStatus += UpdateButtonMA;
        Locale.LanguageChanged += OnLanguageChanged;
        DataContext = this;
        MainContent.Content = Pages.Content;
        Pages.ShowView("general", Game.Id);
    }


    protected async Task OnLoaded()
    {
        if (isLoaded || isInitializing)
            return;

        isInitializing = true;

        try
        {
            try
            {
                ProfileService.GetActiveProfilesPath();
            }
            catch (Exception ex)
            {
                Logger.Error("Profiles preparation failed.", ex);
                Notify.ShowError(Locale.Get("ClientChangeFailed"), ex.Message);
            }

            _ = LoadPermanentNotificationsAsync();

            await Game.CheckInstall();

            ClientData[] clients = [];

            if (Game.IsInstall)
            {
                try
                {
                    Game.GetCurrentClient();
                }
                catch (GameNotSetRegistryException)
                {
                    Logger.Warning("Current client not selected.");
                }

                clients = await Game.GetClients();
            }
            await UpdateClients(clients);
            await UpdateMods();

            isLoaded = true;

            _ = RefreshRemoteDataAsync(clients);

            _ = UpdateLabelPlayers();
            _ = UpdateLabelPing();

            await UpdateButtonMA(Game.Status);
        }
        finally
        {
            isInitializing = false;
        }
    }
    private async Task RefreshRemoteDataAsync(ClientData[] clients)
    {
        await Task.WhenAll(
            RefreshRemoteClientsAsync(clients),
            RefreshRemoteModsAsync(),
            UpdatePlatformStatus());
    }

    private async Task RefreshRemoteClientsAsync(ClientData[] clients)
    {
        try
        {
            var serverClients = await Launcher.GetAvailableClientsAsync(Game.Id);
            await UpdateClients(clients, serverClients);

            Logger.Info($"Remote clients loaded: {serverClients.Length}");
        }
        catch (Exception ex)
        {
            Logger.Warning($"Failed to refresh remote clients: {ex.Message}");
        }
    }

    private async Task RefreshRemoteModsAsync()
    {
        try
        {
            var serverMods = await Launcher.GetAvailableModsAsync(Game.Id);
            await UpdateMods(serverMods);

            Logger.Info($"Remote mods loaded: {serverMods.Length}");
        }
        catch (Exception ex)
        {
            Logger.Warning($"Failed to refresh remote mods: {ex.Message}");
        }
    }
    private async Task LoadPermanentNotificationsAsync()
    {
        try
        {
            var notifications = await Launcher.Server.GetNotifications(
                Locale.CurrentCulture.TwoLetterISOLanguageName);

            await Dispatcher.UIThread.InvokeAsync(() =>
            {
                StackPanelNotifi.Children.Clear();

                foreach (var notification in notifications)
                {
                    ShowPermNotifi(
                        notification.Text,
                        notification.IsCritical
                            ? NotificationType.Error
                            : NotificationType.Information);
                }
            });
        }
        catch (Exception ex)
        {
            Logger.Warning(
                $"Failed to load permanent notifications: {ex.Message}");
        }
    }
    public void ShowPermNotifi(string text, NotificationType type)
    {
        Banner banner = new Banner() {HorizontalContentAlignment = HorizontalAlignment.Left, CanClose = true, Type = type};
        banner.Content = new HtmlPanel() {Text = $"<html><head><style>body {{color:white; margin: 0px; padding: 0px;}} p {{margin: 0px; padding: 0px;}}</style></head><body>{text}</body></html>"}; //<html><head><style>body {color:white;} p {margin: 0px; padding: 0px;}</style></head><body><p>1213</p></body></html>
        this.StackPanelNotifi.Children.Add(banner);
    }

    private void OnLanguageChanged(object? sender, EventArgs e)
    {
        Dispatcher.UIThread.Post(() =>
        {
            RefreshLocalization();

            if (isLoaded)
                _ = LoadPermanentNotificationsAsync();
        });
    }
    private void MainTabs_OnSelectionChanged(object? sender, SelectionChangedEventArgs e)
    {
        if (Pages == null || Game == null || MainTabs?.SelectedItem == null)
            return;

        if (MainTabs.SelectedItem == TabMaps)
            Pages.ShowView("maps", Game);
        else if (MainTabs.SelectedItem == TabMain)
            Pages.ShowView("general", Game.Id);
        else if (MainTabs.SelectedItem == TabNews)
            Pages.ShowView("news", Game);
    }
    private void RefreshLocalization()
    {
        TabMain.Content = Locale.Get("Main");
        TabHeadquarters.Content = Locale.Get("Headquarters");
        TabCommunity.Content = Locale.Get("Community");
        TabMaps.Content = Locale.Get("Maps");
        TabLeaderboard.Content = Locale.Get("Leaderboard");
        TabBanlist.Content = Locale.Get("Banlist");
        TabNews.Content = Locale.Get("News");

        LaunchpadTitle.Text = Locale.Get("Launchpad");
        PlatformLabel.Text = Locale.Get("Platform");
        ModLabel.Text = Locale.Get("Mod");
        PlayersLabel.Text = Locale.Get("Players");
        PingLabel.Text = Locale.Get("Ping");
        PlatformAccessLabel.Text = Locale.Get("PlatformAccess");

        ButtonParams.Content = Locale.Get("Parameters");
        _ = UpdateButtonMA(Game.Status);
    }
    protected override void OnDetachedFromVisualTree(
    Avalonia.VisualTreeAttachmentEventArgs e)
    {
        Locale.LanguageChanged -= OnLanguageChanged;
        base.OnDetachedFromVisualTree(e);
    }
    private async Task SyncInstalledClientsAsync(ClientData[] clients)
    {
        isSyncingClients = true;
        clientSyncFailed = false;
        await UpdateButtonMA(Game.Status);

        try
        {
            var update = new ClientUpdateService();
            int checkedClients = 0;

            foreach (var client in clients)
            {
                string id = client.ID;

                if (string.IsNullOrWhiteSpace(id) ||
                    id.Equals(Launcher.ClientId, StringComparison.OrdinalIgnoreCase))
                    continue;

                checkedClients++;

                try
                {
                    await update.SyncClientAsync(
                        Launcher.ServerAddress,
                        Game.Id,
                        Game.GetPath(),
                        id);

                    Logger.Info($"Client synchronization completed: {id}");
                }
                catch (Exception ex)
                {
                    clientSyncFailed = true;
                    Logger.Error($"Client synchronization failed: {id}", ex);
                    Notify.ShowError($"Ошибка синхронизации {id}", ex.Message);
                }
            }

            if (checkedClients == 0)
                Logger.Info("Client synchronization skipped: no additional clients installed.");
        }
        finally
        {
            isSyncingClients = false;
            await UpdateButtonMA(Game.Status);
        }
    }

    private string GetSelectedClientId()
    {
        if (ComboBoxClients.SelectedItem is ComboBoxItem item)
            return item.Name?.Split('_').Last() ?? Launcher.ClientId;

        return Launcher.ClientId;
    }

    private bool IsClientInstalled(string clientId)
    {
        if (!Game.IsInstall ||
            !Game.TryGetPath(out string? gamePath) ||
            string.IsNullOrWhiteSpace(gamePath))
            return false;

        var client = Game.Clients.Values.FirstOrDefault(c =>
            c.ID.Equals(clientId, StringComparison.OrdinalIgnoreCase));

        if (client?.Files == null || client.Files.Length == 0)
            return false;

        string clientPath = Path.Combine(
            gamePath,
            Launcher.ClientsDir,
            clientId);

        string manifestPath = Path.Combine(
            clientPath,
            Launcher.ClientManifestFilename);

        if (!System.IO.File.Exists(manifestPath))
            return false;

        return client.Files.All(file =>
            System.IO.File.Exists(
                Path.Combine(
                    clientPath,
                    file.Replace('/', Path.DirectorySeparatorChar))));
    }

    private async Task SwitchClientWithProfilesAsync(string clientId)
    {
        string currentClient;

        try { currentClient = Game.GetCurrentClient(); }
        catch { currentClient = Launcher.ClientId; }

        var profiles = new ProfileService();
        await profiles.SwitchAsync(currentClient, clientId);

        try
        {
            await Game.ChangeClientGame(clientId);
            Game.SetCurrentClient(clientId);
        }
        catch
        {
            if (!currentClient.Equals(clientId, StringComparison.OrdinalIgnoreCase))
                await profiles.SwitchAsync(clientId, currentClient);

            throw;
        }
    }
    private async Task UpdateMods(GameMod[]? serverMods = null)
    {
        isUpdatingMods = true;
        ComboBoxMods.IsEnabled = false;

        try
        {
            string? previousId = selectedMod?.Id;

            if (ComboBoxMods.SelectedItem is ComboBoxItem selected)
                previousId = selected.Tag?.ToString() ?? previousId;

            installedModIds.Clear();

            var mods = new Dictionary<string, GameMod>(
                StringComparer.OrdinalIgnoreCase);
            if (Game.TryGetPath(out string? gamePath) && gamePath != null)
            {
                string modsPath = Path.Combine(gamePath, "mods");

                if (Directory.Exists(modsPath))
                {
                    foreach (string directory in Directory.GetDirectories(modsPath))
                    {
                        string id = Path.GetFileName(directory);

                        if (string.IsNullOrWhiteSpace(id))
                            continue;

                        installedModIds.Add(id);

                        mods[id] = new GameMod
                        {
                            Id = id,
                            Name = id,
                            Version = "",
                            Developer = "",
                            HasFiles = false,
                            HasDefault = id.Equals(
                                "bf2142",
                                StringComparison.OrdinalIgnoreCase)
                        };
                    }
                }
            }
            if (serverMods != null)
            {
                foreach (var mod in serverMods)
                {
                    if (string.IsNullOrWhiteSpace(mod.Id))
                        continue;

                    mods[mod.Id] = mod;
                }
            }

            availableMods = mods.Values
                .OrderByDescending(m => installedModIds.Contains(m.Id))
                .ThenBy(m => m.Name)
                .ToArray();

            ComboBoxMods.Items.Clear();

            foreach (var mod in availableMods)
            {
                bool installed = installedModIds.Contains(mod.Id);

                ComboBoxMods.Items.Add(new ComboBoxItem
                {
                    Content = $"{mod.Name}" +
                        (string.IsNullOrWhiteSpace(mod.Version)
                            ? ""
                            : $" {mod.Version}"),
                    Tag = mod.Id,
                    Foreground = installed
                        ? Brushes.White
                        : Brushes.Gray
                });
            }

            var defaultMod =
                availableMods.FirstOrDefault(m =>
                    installedModIds.Contains(m.Id) && m.HasDefault)
                ?? availableMods.FirstOrDefault(m =>
                    installedModIds.Contains(m.Id))
                ?? availableMods.FirstOrDefault(m => m.HasDefault)
                ?? availableMods.FirstOrDefault();

            var preferredMod = availableMods.FirstOrDefault(m =>
                m.Id.Equals(previousId, StringComparison.OrdinalIgnoreCase));

            selectedMod = preferredMod ?? defaultMod;

            ComboBoxMods.SelectedItem = ComboBoxMods.Items
                .Cast<ComboBoxItem>()
                .FirstOrDefault(item =>
                    item.Tag?.ToString() == selectedMod?.Id);

            ComboBoxMods.IsEnabled = availableMods.Length > 0;

            Logger.Info(
                $"Loaded mods: total={availableMods.Length}, " +
                $"installed={installedModIds.Count}, " +
                $"remote={serverMods?.Length ?? 0}");
        }
        catch (Exception ex)
        {
            Logger.Error("Failed to load local mods.", ex);
            ComboBoxMods.IsEnabled = ComboBoxMods.Items.Count > 0;
        }
        finally
        {
            isUpdatingMods = false;
        }
    }

    private async Task UpdatePlatformStatus()
    {
        try
        {
            ServerStatus status = await Launcher.Server.GetStatus();

            string statusText = status switch
            {
                ServerStatus.Ok => "OK",
                ServerStatus.Maintenance => "Maintenance",
                ServerStatus.Unavailable => "Unavailable",
                ServerStatus.Degraded => "Degraded",
                _ => "Unknown"
            };

            await Dispatcher.UIThread.InvokeAsync(() =>
            {
                PlatformAccessStatus.Text = statusText;

                PlatformAccessStatus.Foreground = status switch
                {
                    ServerStatus.Ok => Brushes.LightGreen,
                    ServerStatus.Maintenance => Brushes.Gold,
                    ServerStatus.Unavailable => Brushes.IndianRed,
                    ServerStatus.Degraded => Brushes.Orange,
                    _ => Brushes.Gray
                };
            });
        }
        catch (Exception ex)
        {
            Logger.Warning($"Failed to get API status: {ex.Message}");

            await Dispatcher.UIThread.InvokeAsync(() =>
            {
                PlatformAccessStatus.Text = "No connection";
                PlatformAccessStatus.Foreground = Brushes.IndianRed;
            });
        }
    }

    protected async Task UpdateClients(
    ClientData[] clients,
    ApiClient[]? serverClients = null)
    {
        isUpdatingClients = true;

        try
        {
            string current;

            try
            {
                current = Game.GetCurrentClient();
            }
            catch
            {
                current = Launcher.ClientId;
            }

            var available = new Dictionary<string, ApiClient>(
                StringComparer.OrdinalIgnoreCase);

            // Remote clients are optional.
            if (serverClients != null)
            {
                foreach (var client in serverClients)
                {
                    if (string.IsNullOrWhiteSpace(client.Ident) ||
                        (!client.Files && !client.Reference))
                        continue;

                    available[client.Ident] = client;
                }
            }

            // Local clients always remain available.
            foreach (var client in clients)
            {
                if (string.IsNullOrWhiteSpace(client.ID))
                    continue;

                if (!available.ContainsKey(client.ID))
                {
                    available[client.ID] = new ApiClient
                    {
                        Ident = client.ID,
                        Name = string.IsNullOrWhiteSpace(client.Name)
                            ? client.ID
                            : client.Name,
                        Files = true
                    };
                }
            }

            ComboBoxClients.Items.Clear();
            ComboBoxClients.SelectedIndex = -1;

            foreach (var client in available.Values.OrderBy(c => c.Name))
            {
                bool installed = IsClientInstalled(client.Ident);

                ComboBoxClients.Items.Add(new ComboBoxItem
                {
                    Content = string.IsNullOrWhiteSpace(client.Name)
                        ? client.Ident
                        : client.Name,

                    Name = $"ComboBoxItemClients_{client.Ident}",
                    Tag = client.Ident,
                    Foreground = installed
                        ? Brushes.White
                        : Brushes.Gray
                });

                if (client.Ident.Equals(
                    current,
                    StringComparison.OrdinalIgnoreCase))
                {
                    ComboBoxClients.SelectedIndex =
                        ComboBoxClients.ItemCount - 1;
                }
            }

            if (ComboBoxClients.SelectedIndex < 0 &&
                ComboBoxClients.ItemCount > 0)
            {
                ComboBoxClients.SelectedIndex = 0;
            }

            Logger.Info(
                $"Loaded clients: total={available.Count}, " +
                $"installed={clients.Length}, " +
                $"remote={serverClients?.Length ?? 0}");
        }
        finally
        {
            isUpdatingClients = false;
        }

        await UpdateButtonMA(Game.Status);
    }
    private async void ButtonNotifications_OnClick(
    object? sender,
    RoutedEventArgs e)
    {
        try
        {
            var notifications = await Launcher.Server.GetNotifications(
                Locale.CurrentCulture.TwoLetterISOLanguageName);

            if (notifications.Length == 0)
            {
                Notify.ShowInfo(
                    Locale.Get("NotificationsTitle"),
                    Locale.Get("NoNotifications"));

                return;
            }

            foreach (var notification in notifications)
            {
                if (notification.IsCritical)
                {
                    Notify.ShowWarning(
                        Locale.Get("NotificationsTitle"),
                        notification.Text);
                }
                else
                {
                    Notify.ShowInfo(
                        Locale.Get("NotificationsTitle"),
                        notification.Text);
                }
            }
        }
        catch (Exception ex)
        {
            Logger.Error("Failed to load notifications.", ex);

            Notify.ShowError(
                Locale.Get("NotificationsTitle"),
                Locale.Get("NotificationsLoadFailed"));
        }
    }
    private async Task UpdateButtonMA(GameStatus status)
    {
        await Dispatcher.UIThread.InvokeAsync(() =>
        {
            if (isSyncingClients)
            {
                Button_MainAction.Content = Locale.Get("ClientSynchronization");
                Button_MainAction.IsEnabled = false;
                return;
            }

            Button_MainAction.IsEnabled = true;

            switch (status)
            {
                case GameStatus.NotInstalled:
                    Button_MainAction.Content = Locale.Get("InstallGame");
                    break;

                case GameStatus.NotRunning:
                    Button_MainAction.Content = Locale.Get(
                        IsClientInstalled(GetSelectedClientId())
                            ? "LaunchGame"
                            : "InstallClient");
                    break;

                case GameStatus.Running:
                    Button_MainAction.Content = Locale.Get("GameRunning");
                    break;

                case GameStatus.Stopping:
                    Button_MainAction.Content = Locale.Get("Stopping");
                    break;
            }
        });
    }

    protected async void Button_MainAction_OnClick(object? sender, RoutedEventArgs e)
    {
        if (isSyncingClients)
            return;

        try
        {
            switch (Game.Status)
            {
                case GameStatus.NotInstalled:
                    {
                        // The game install always sets up Original, so remember the platform picked before it.
                        string chosenClient = GetSelectedClientId();

                        var context = new DialogContext();
                        await OverlayDialog.ShowCustomAsync<SimpInst>(new SimpInst(Launcher, Game) { DataContext = context }, context, hostId: "main", options: new OverlayDialogOptions { CanResize = false });
                        await Game.CheckInstall();
                        await UpdateButtonMA(Game.Status);

                        if (!Game.IsInstall)
                            break;

                        await UpdateClients(await Game.GetClients());

                        if (!chosenClient.Equals(Launcher.ClientId, StringComparison.OrdinalIgnoreCase))
                        {
                            SelectClientInComboBox(chosenClient);
                            await InstallAndSwitchClientAsync(chosenClient);
                            await UpdateButtonMA(Game.Status);
                        }

                        break;
                    }

                case GameStatus.NotRunning:
                    {
                        string clientId = GetSelectedClientId();

                        if (!IsClientInstalled(clientId))
                        {
                            await InstallAndSwitchClientAsync(clientId);
                            break;
                        }
                        string currentClient;

                        try
                        {
                            currentClient = Game.GetCurrentClient();
                        }
                        catch
                        {
                            currentClient = Launcher.ClientId;
                        }

                        if (!currentClient.Equals(clientId, StringComparison.OrdinalIgnoreCase))
                        {
                            Logger.Info($"Launch requires client switch: {currentClient} -> {clientId}");

                            await SwitchClientWithProfilesAsync(clientId);
                        }

                        string activeClient = Game.GetCurrentClient();

                        if (!activeClient.Equals(clientId, StringComparison.OrdinalIgnoreCase))
                            throw new InvalidOperationException(
                                $"Failed to switch platform. Selected: {clientId}, active: {activeClient}");

                        Logger.Info($"Launching game with client: {activeClient}");

                        await Game.Launch();
                        break;
                    }

                case GameStatus.Running:
                case GameStatus.Stopping:
                    break;
            }
        }
        catch (Exception ex)
        {
            Logger.Error("Main action failed.", ex);
            Notify.ShowError(Locale.Get("GameLaunchFailed"), ex.Message);
        }
    }

    private async Task InstallAndSwitchClientAsync(string clientId)
    {
        Button_MainAction.IsEnabled = false;

        try
        {
            var context = new DialogContext();
            var window = new SimpInst(Launcher, Game, clientId, false) { DataContext = context };
            await OverlayDialog.ShowCustomAsync<SimpInst>(window, context, hostId: "main", options: new OverlayDialogOptions { CanResize = false });

            if (!window.OperationSucceeded)
                return;

            await Game.GetClients();

            if (!IsClientInstalled(clientId))
                throw new Exception($"Клиент '{clientId}' не установлен.");

            await SwitchClientWithProfilesAsync(clientId);
            await UpdateClients(await Game.GetClients());
            await UpdateButtonMA(Game.Status);
        }
        catch (Exception ex)
        {
            Notify.ShowError(Locale.Get("ClientChangeFailed"), ex.Message);
        }
        finally
        {
            Button_MainAction.IsEnabled = true;
        }
    }

    // Selects the platform in the dropdown without starting a platform switch.
    private void SelectClientInComboBox(string clientId)
    {
        bool wasUpdating = isUpdatingClients;
        isUpdatingClients = true;

        try
        {
            foreach (ComboBoxItem item in ComboBoxClients.Items)
            {
                if (item.Name?.EndsWith($"_{clientId}", StringComparison.OrdinalIgnoreCase) == true)
                {
                    ComboBoxClients.SelectedItem = item;
                    break;
                }
            }
        }
        finally
        {
            isUpdatingClients = wasUpdating;
        }
    }

    private async void ButtonSettings_OnClick(object? sender, RoutedEventArgs e)
    {
        var context = new DialogContext();
        await OverlayDialog.ShowCustomAsync<SettingsGear>(new SettingsGear(Game) { DataContext = context }, context, hostId: "main", new OverlayDialogOptions { CanResize = false });
    }

    private async Task UpdateLabelPlayers()
    {
        await Dispatcher.UIThread.InvokeAsync(() =>
        {
            this.Players.IsVisible = !this.Players.IsVisible;
            this.LoadingIconPlayers.IsVisible = !this.LoadingIconPlayers.IsVisible;
        });
        
        try
        {
            int num = await this.Launcher.Server.GetNumberPlayers("bf2142", this.GetSelectedClientId());
            await Dispatcher.UIThread.InvokeAsync(() => { this.Players.Text = num.ToString(); });
        }
        catch (Exception e)
        {
            await Dispatcher.UIThread.InvokeAsync(() => { this.Players.Text = "-1"; });
        }
        finally
        {
            await Dispatcher.UIThread.InvokeAsync(() =>
            {
                this.Players.IsVisible = !this.Players.IsVisible;
                this.LoadingIconPlayers.IsVisible = !this.LoadingIconPlayers.IsVisible;
            });
        }
    }
    
    private async Task UpdateLabelPing()
    {
        await Dispatcher.UIThread.InvokeAsync(() =>
        {
            this.Ping.IsVisible = !this.Ping.IsVisible;
            this.LoadingIconPing.IsVisible = !this.LoadingIconPing.IsVisible;
        });

        try
        {
            GameClient client = await this.Launcher.Server.GetGameClient("bf2142", this.GetSelectedClientId());
            TimeSpan? delay = await client.DetermineDelay();
            await Dispatcher.UIThread.InvokeAsync(() => { this.Ping.Text = delay is { } ping ? $"{ping.TotalMilliseconds:0} ms" : "—"; });

        }
        catch (Exception e)
        {
            await Dispatcher.UIThread.InvokeAsync(() => { this.Ping.Text = "—"; });
        }
        finally
        {
            await Dispatcher.UIThread.InvokeAsync(() =>
            {
                this.Ping.IsVisible = !this.Ping.IsVisible;
                this.LoadingIconPing.IsVisible = !this.LoadingIconPing.IsVisible;
            });
        }
    }
  
    private void ComboBoxMods_OnSelectionChanged(
    object? sender,
    SelectionChangedEventArgs e)
    {
        if (isUpdatingMods ||
            ComboBoxMods.SelectedItem is not ComboBoxItem item)
            return;

        string? modId = item.Tag?.ToString();

        selectedMod = availableMods.FirstOrDefault(m =>
            m.Id.Equals(modId, StringComparison.OrdinalIgnoreCase));

        if (selectedMod != null)
            Logger.Info($"Selected mod: {selectedMod.Name} ({selectedMod.Id})");
    }
    private async void ComboBoxClients_OnSelectionChanged(
        object? sender,
        SelectionChangedEventArgs e)
    {
        if (!isLoaded ||
            isUpdatingClients ||
            !Game.IsInstall ||
            ComboBoxClients.SelectedItem is not ComboBoxItem)
            return;

        string currentClient;

        try { currentClient = Game.GetCurrentClient(); }
        catch { currentClient = Launcher.ClientId; }

        string targetClient = GetSelectedClientId();

        if (!IsClientInstalled(targetClient))
        {
            await UpdateButtonMA(Game.Status);
            return;
        }

        if (Game.Status != GameStatus.NotRunning)
        {
            isUpdatingClients = true;

            try
            {
                foreach (ComboBoxItem item in ComboBoxClients.Items)
                {
                    if (item.Name?.EndsWith(
                        $"_{currentClient}",
                        StringComparison.OrdinalIgnoreCase) == true)
                    {
                        ComboBoxClients.SelectedItem = item;
                        break;
                    }
                }
            }
            finally
            {
                isUpdatingClients = false;
            }

            return;
        }

        isUpdatingClients = true;
        ComboBoxClients.IsEnabled = false;

        try
        {
            await SwitchClientWithProfilesAsync(targetClient);

            Logger.Info($"Selected client changed: {currentClient} -> {targetClient}");

            _ = UpdateLabelPlayers();
            _ = UpdateLabelPing();
        }
        catch (Exception ex)
        {
            Logger.Error("Client profile switch failed.", ex);

            Notify.ShowError(
                Locale.Get("ClientChangeFailed"),
                ex.Message);

            foreach (ComboBoxItem item in ComboBoxClients.Items)
            {
                if (item.Name?.EndsWith(
                    $"_{currentClient}",
                    StringComparison.OrdinalIgnoreCase) == true)
                {
                    ComboBoxClients.SelectedItem = item;
                    break;
                }
            }
        }
        finally
        {
            isUpdatingClients = false;
            ComboBoxClients.IsEnabled = true;

            await UpdateButtonMA(Game.Status);
        }
    }


    private async void ButtonParams_OnClick(object? sender, RoutedEventArgs e)
    {
        var context = new DialogContext();
        await OverlayDialog.ShowCustomAsync<LaunchSettings>(new LaunchSettings(Game) { DataContext = context }, context, hostId: "main", new OverlayDialogOptions { CanResize = false });
    }

    private void Telegram_Click(object? sender, RoutedEventArgs e)
    {
        Process.Start(new ProcessStartInfo { FileName = "https://t.me/VSEM2142", UseShellExecute = true });
    }

    private void Discord_Click(object? sender, RoutedEventArgs e)
    {
        Process.Start(new ProcessStartInfo { FileName = "https://discord.gg/Gu47txvTkW", UseShellExecute = true });
    }
}


using Avalonia;
using Avalonia.Controls;
using Avalonia.Input.Platform;
using Avalonia.Interactivity;
using Avalonia.Media;
using Avalonia.Platform.Storage;
using Avalonia.Threading;
using Irihi.Avalonia.Shared.Contracts;
using NBL;
using NBL.Models;
using NBL.Services;
using NBLApp.Localization;
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.Json;
using System.Threading.Tasks;

namespace NBLApp.Forms;

public partial class SettingsGear : UserControl
{
    private readonly Game Game;
    private readonly DisplayModeService DisplayModeService = new();

    private VideoSettingsService? VideoSettingsService;
    private List<DisplayMode> AvailableDisplayModes = new();
    private GameVideoSettings VideoSettings = new();
    private string LoadedVideoSettings = "";
    private bool VideoSettingsAvailable;

    private AudioSettingsService? AudioSettingsService;
    private GameAudioSettings AudioSettings = new();
    private string LoadedAudioSettings = "";
    private bool AudioSettingsAvailable;
    private string? _selectedGamePath;

    public string LogDirectory => Logger.LogDirectory;
    public string DemoDirectory => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments),"Battlefield 2142","Profiles","Default","demos");
    public string LauncherVersion => Assembly.GetExecutingAssembly().GetName().Version?.ToString() ?? "Unknown";
    private static readonly int[] FpsLimits =
    {0, 30, 60, 100, 120, 144, 165, 180, 200, 240, 480, 500, 1000};

    private int FpsLimit = 100;
    private bool VoiceHelpEnabled = false;
    protected override void OnAttachedToVisualTree(
    VisualTreeAttachmentEventArgs e)
    {
        base.OnAttachedToVisualTree(e);

        LocaleProvider.Instance.LanguageChanged -= OnLanguageChanged;
        LocaleProvider.Instance.LanguageChanged += OnLanguageChanged;
    }
    public SettingsGear(Game game)
    {
        Game = game;
        InitializeComponent();
        DataContext = this;

        ConfigureCheckBoxText(CheckBoxBloom);
        ConfigureCheckBoxText(CheckBoxVoiceHelp);
        ConfigureCheckBoxText(CheckBoxVoipEnabled);
        ConfigureCheckBoxText(CheckBoxVoipPushToTalk);
        ConfigureCheckBoxText(CheckBoxVoipBoost);

        LoadLanguageSettings();

        if (Game.TryGetPath(out _))
            Game.SyncProfileSettings();

        LoadVideoSettings();
        LoadAudioSettings();
        LoadGameConfigSettings();
        LoadGameLanguage();
        LoadGameKey();
        LoadGamePath();
    }

    private void LoadLanguageSettings()
    {
        var registry = Game.GetRegistry();
        if (!registry.HasSection("launcher"))
            registry.AddSection("launcher");

        ComboBoxLanguage.SelectedIndex = registry.Get("launcher", "language", "auto") switch
        {
            "ru-RU" => 1,
            "en-US" => 2,
            _ => 0
        };
    }

    private void SaveLanguageSettings()
    {
        string language = ComboBoxLanguage.SelectedIndex switch
        {
            1 => "ru-RU",
            2 => "en-US",
            _ => "auto"
        };

        var registry = Game.GetRegistry();
        if (!registry.HasSection("launcher"))
            registry.AddSection("launcher");

        registry.Set("launcher", "language", language);
        Locale.SetLanguage(language);
    }

    private void LoadGameLanguage()
    {
        GameLanguageComboBox.SelectedIndex =
            LanguageKeyService.GetLanguage() == "Russian" ? 1 : 0;
    }

    private bool SaveGameLanguage()
    {
        string language = GameLanguageComboBox.SelectedIndex == 1 ? "Russian" : "English";
        return LanguageKeyService.GetLanguage() == language ||
               LanguageKeyService.SetLanguage(language);
    }

    private void LoadGameKey()
    {
        TextBoxGameKeyMd5.Text = RegistryKeyService.GetKeyMd5() ?? "";
    }

    private void ButtonGenerateGameKey_OnClick(object? sender, RoutedEventArgs e)
    {
        if (RegistryKeyService.GenerateAndSetKey())
            LoadGameKey();
    }
    private void ButtonToggleGameKeyHash_OnClick(
    object? sender,
    RoutedEventArgs e)
    {
        TextBoxGameKeyMd5.RevealPassword =
            !TextBoxGameKeyMd5.RevealPassword;
    }
    private async void ButtonCopyGameKeyHash_OnClick(object? sender, RoutedEventArgs e)
    {
        try
        {
            string? hash = TextBoxGameKeyMd5.Text;
            if (string.IsNullOrWhiteSpace(hash))
                return;

            await TopLevel.GetTopLevel(this)?.Clipboard?.SetTextAsync(hash)!;
        }
        catch (Exception ex)
        {
            Logger.Error("Failed to copy game key hash", ex);
        }
    }
    private void LoadGamePath()
    {
        if (Game.TryGetPath(out string? path))
        {
            _selectedGamePath = path;
            TextBoxGamePath.Text = path;
        }
        else
        {
            _selectedGamePath = null;
            TextBoxGamePath.Text = "";
        }
    }

    private async void ButtonOpenGamePath_OnClick(
        object? sender, RoutedEventArgs e)
    {
        try
        {
            string? path = _selectedGamePath;

            if (string.IsNullOrWhiteSpace(path) ||
                !Directory.Exists(path))
                return;

            var topLevel = TopLevel.GetTopLevel(this);

            if (topLevel != null)
            {
                await topLevel.Launcher.LaunchDirectoryInfoAsync(
                    new DirectoryInfo(path));
            }
        }
        catch (Exception ex)
        {
            Logger.Error("Failed to open game directory", ex);
        }
    }

    private async void ButtonChangeGamePath_OnClick(
        object? sender, RoutedEventArgs e)
    {
        try
        {
            var topLevel = TopLevel.GetTopLevel(this);

            if (topLevel == null)
                return;

            var folders = await topLevel.StorageProvider.OpenFolderPickerAsync(
                new FolderPickerOpenOptions
                {
                    Title = Locale.Get("GamePathSelectTitle"),
                    AllowMultiple = false
                });

            if (folders.Count == 0)
                return;

            string path = folders[0].Path.LocalPath;

            if (!File.Exists(Path.Combine(path, "BF2142.exe")))
            {
                Logger.Warning($"Invalid game directory selected: {path}");
                return;
            }

            _selectedGamePath = Path.GetFullPath(path);
            TextBoxGamePath.Text = _selectedGamePath;
        }
        catch (Exception ex)
        {
            Logger.Error("Failed to select game directory", ex);
        }
    }
    private bool SaveGamePath()
    {
        if (string.IsNullOrWhiteSpace(_selectedGamePath))
            return Game.TryGetPath(out _);

        string path = Path.GetFullPath(_selectedGamePath);

        if (!Directory.Exists(path) ||
            !File.Exists(Path.Combine(path, "BF2142.exe")))
        {
            Logger.Warning($"Invalid game path: {path}");
            return false;
        }

        if (Game.TryGetPath(out string? currentPath) &&
            string.Equals(
                Path.GetFullPath(currentPath),
                path,
                StringComparison.OrdinalIgnoreCase))
        {
            return true;
        }

        // Сначала регистрируем новую папку в Windows.
        if (!RegistryKeyService.RegisterGame(path))
        {
            Logger.Warning($"Failed to register new game path: {path}");
            return false;
        }

        // После успешной регистрации сохраняем путь лаунчера.
        var registry = Game.GetRegistry();

        if (!registry.HasSection(Game.Id))
            registry.AddSection(Game.Id);

        registry.Set(Game.Id, "path", path);

        Logger.Info($"Game path changed: '{currentPath}' -> '{path}'");

        return true;
    }
    private void DisableVideoSettings()
    {
        VideoSettingsAvailable = false;

        foreach (var control in new Control[]
        {
        ComboBoxDisplayMode, ComboBoxFpsLimit,
        ComboBoxTerrain, ComboBoxGeometry, ComboBoxLighting,
        ComboBoxDynamicLighting, ComboBoxDynamicShadows,
        ComboBoxEffects, ComboBoxTextures, ComboBoxTextureFiltering,
        ComboBoxAntialiasing, SliderViewDistance, CheckBoxBloom
        })
            control.IsEnabled = false;

        TextBlockVideoSettingsStatus.IsVisible = true;
    }
    private async Task<bool> SaveGamePathAsync()
    {
        if (string.IsNullOrWhiteSpace(_selectedGamePath))
            return true;

        string path = Path.GetFullPath(_selectedGamePath);

        if (!Directory.Exists(path) ||
            !File.Exists(Path.Combine(path, "BF2142.exe")))
        {
            Logger.Warning($"Invalid game path: {path}");
            return false;
        }

        string? currentPath = null;
        Game.TryGetPath(out currentPath);

        if (string.Equals(
            currentPath,
            path,
            StringComparison.OrdinalIgnoreCase))
        {
            return true;
        }

        if (!RegistryKeyService.RegisterGame(path))
        {
            Logger.Warning($"Failed to register new game path: {path}");
            return false;
        }

        var registry = Game.GetRegistry();

        if (!registry.HasSection(Game.Id))
            registry.AddSection(Game.Id);

        registry.Set(Game.Id, "path", path);

        await Game.CheckInstall();

        Logger.Info($"Game path changed: '{currentPath}' -> '{path}'");

        return true;
    }
    private void LoadVideoSettings()
    {
        if (!Game.TryGetPath(out _))
        {
            DisableVideoSettings();
            return;
        }
        try
        {
            VideoSettingsService = new VideoSettingsService(VideoSettingsPath.GetPath());
            VideoSettings = VideoSettingsService.Load();
            LoadedVideoSettings = JsonSerializer.Serialize(VideoSettings);
            VideoSettingsAvailable = true;
            TextBlockVideoSettingsStatus.IsVisible = false;

            AvailableDisplayModes = DisplayModeService.GetModes()
     .Distinct()
     .OrderBy(x => x.Width)
     .ThenBy(x => x.Height)
     .ThenBy(x => x.RefreshRate)
     .ToList();

            // Если разрешение ещё не сохранено,
            // используем текущее разрешение Windows.
            if (!VideoSettings.HasSavedResolution)
            {
                DisplayMode? detectedMode =
                    DisplayModeService.GetCurrentMode();

                if (detectedMode != null)
                {
                    VideoSettings.ResolutionWidth = detectedMode.Width;
                    VideoSettings.ResolutionHeight = detectedMode.Height;
                    VideoSettings.RefreshRate = detectedMode.RefreshRate;
                }
            }

            var currentMode = new DisplayMode(
                VideoSettings.ResolutionWidth,
                VideoSettings.ResolutionHeight,
                VideoSettings.RefreshRate);

            // Не теряем сохранённый режим, даже если его сейчас нет
            // среди режимов, которые сообщает Windows.
            if (!AvailableDisplayModes.Contains(currentMode))
                AvailableDisplayModes.Insert(0, currentMode);

            ComboBoxDisplayMode.ItemsSource = AvailableDisplayModes
                .Select(x => $"{x.Width} × {x.Height} · {x.RefreshRate} Hz")
                .ToList();

            ComboBoxDisplayMode.SelectedIndex =
                AvailableDisplayModes.IndexOf(currentMode);

            FillQualityComboBox(ComboBoxTerrain, VideoSettings.TerrainQuality);
            FillQualityComboBox(ComboBoxGeometry, VideoSettings.GeometryQuality);
            FillQualityComboBox(ComboBoxLighting, VideoSettings.LightingQuality);
            FillQualityComboBox(ComboBoxDynamicLighting, VideoSettings.DynamicLightingQuality, canBeOff: true);
            FillQualityComboBox(ComboBoxDynamicShadows, VideoSettings.DynamicShadowsQuality, canBeOff: true);
            FillQualityComboBox(ComboBoxEffects, VideoSettings.EffectsQuality);
            FillQualityComboBox(ComboBoxTextures, VideoSettings.TextureQuality);
            FillQualityComboBox(ComboBoxTextureFiltering, VideoSettings.TextureFilteringQuality);

            ComboBoxAntialiasing.ItemsSource = new[] { Locale.Get("Off"), "2x", "4x", "8x" };
            ComboBoxAntialiasing.SelectedIndex = VideoSettings.AntialiasingSamples switch
            {
                2 => 1,
                4 => 2,
                8 => 3,
                _ => 0
            };

            SliderViewDistance.Value = Math.Clamp(VideoSettings.ViewDistanceScale, 0f, 1f);
            CheckBoxBloom.IsChecked = VideoSettings.UseBloom;

            UpdateResolutionAvailability();
        }
        catch
        {
            DisableVideoSettings();
        }
    }
    private void UpdateResolutionAvailability()
    {
        ComboBoxDisplayMode.IsEnabled = VideoSettingsAvailable;
    }
    // The game stores Low/Medium/High as 1-3; dynamic light and shadows can also be Off (0).
    private void FillQualityComboBox(ComboBox comboBox, int value, bool canBeOff = false)
    {
        List<string> items = new();

        if (canBeOff)
            items.Add(Locale.Get("Off"));

        items.AddRange(new[] { Locale.Get("Low"), Locale.Get("Medium"), Locale.Get("High") });

        comboBox.ItemsSource = items;
        comboBox.SelectedIndex = canBeOff
            ? Math.Clamp(value, 0, 3)
            : Math.Clamp(value, 1, 3) - 1;
    }

    private static int GetQuality(ComboBox comboBox, bool canBeOff = false) =>
        Math.Max(comboBox.SelectedIndex, 0) + (canBeOff ? 0 : 1);
    private void SaveVideoSettings()
    {
        if (!VideoSettingsAvailable || VideoSettingsService == null)
            return;

        if (ComboBoxDisplayMode.SelectedIndex >= 0 &&
            ComboBoxDisplayMode.SelectedIndex < AvailableDisplayModes.Count)
        {
            DisplayMode mode =
                AvailableDisplayModes[ComboBoxDisplayMode.SelectedIndex];

            VideoSettings.ResolutionWidth = mode.Width;
            VideoSettings.ResolutionHeight = mode.Height;
            VideoSettings.RefreshRate = mode.RefreshRate;
        }

        VideoSettings.TerrainQuality = GetQuality(ComboBoxTerrain);
        VideoSettings.GeometryQuality = GetQuality(ComboBoxGeometry);
        VideoSettings.LightingQuality = GetQuality(ComboBoxLighting);
        VideoSettings.DynamicLightingQuality = GetQuality(ComboBoxDynamicLighting, canBeOff: true);
        VideoSettings.DynamicShadowsQuality = GetQuality(ComboBoxDynamicShadows, canBeOff: true);
        VideoSettings.EffectsQuality = GetQuality(ComboBoxEffects);
        VideoSettings.TextureQuality = GetQuality(ComboBoxTextures);
        VideoSettings.TextureFilteringQuality = GetQuality(ComboBoxTextureFiltering);

        VideoSettings.AntialiasingSamples = ComboBoxAntialiasing.SelectedIndex switch
        {
            1 => 2,
            2 => 4,
            3 => 8,
            _ => 0
        };

        VideoSettings.ViewDistanceScale = (float)SliderViewDistance.Value;
        VideoSettings.UseBloom = CheckBoxBloom.IsChecked == true;

        if (JsonSerializer.Serialize(VideoSettings) != LoadedVideoSettings)
            ApplyLauncherSettings(VideoSettings, null);
    }

    private void ApplyLauncherSettings(GameVideoSettings? video, GameAudioSettings? audio)
    {
        var sync = new ProfileSettingsSync(Game.GetRegistry(), Game.Id);

        if (video != null)
            sync.SaveVideo(video);
        if (audio != null)
            sync.SaveAudio(audio);

        var profiles = new ProfileService();
        string root = profiles.PrepareLive();

        if (!profiles.IsShared)
        {
            sync.ApplyToAll(root, video, audio);
            return;
        }

        if (video != null)
            VideoSettingsService?.Save(video);
        if (audio != null)
            AudioSettingsService?.Save(audio);
    }
    private void DisableAudioSettings()
    {
        AudioSettingsAvailable = false;

        foreach (var control in new Control[]
        {
        SliderEffectsVolume, SliderMusicVolume, SliderVoiceVolume,
        ComboBoxSoundQuality, CheckBoxVoiceHelp,
        CheckBoxVoipEnabled, SliderVoipPlaybackVolume,
        SliderVoipCaptureVolume, CheckBoxVoipPushToTalk,
        CheckBoxVoipBoost
        })
            control.IsEnabled = false;

        TextBlockAudioSettingsStatus.IsVisible = true;
    }

    private void LoadAudioSettings()
    {
        if (!Game.TryGetPath(out _))
        {
            DisableAudioSettings();
            return;
        }
        try
        {
            AudioSettingsService = new AudioSettingsService(AudioSettingsPath.GetPath());
            AudioSettings = AudioSettingsService.Load();
            LoadedAudioSettings = JsonSerializer.Serialize(AudioSettings);
            AudioSettingsAvailable = true;
            TextBlockAudioSettingsStatus.IsVisible = false;

            SliderEffectsVolume.Value = Math.Clamp(AudioSettings.EffectsVolume, 0f, 1f);
            SliderMusicVolume.Value = Math.Clamp(AudioSettings.MusicVolume, 0f, 1f);
            SliderVoiceVolume.Value = Math.Clamp(AudioSettings.VoiceVolume, 0f, 1f);

            ComboBoxSoundQuality.ItemsSource = new[]
            {
                Locale.Get("Low"), Locale.Get("Medium"), Locale.Get("High")
            };

            ComboBoxSoundQuality.SelectedIndex = AudioSettings.SoundQuality switch
            {
                "Medium" => 1,
                "High" => 2,
                _ => 0
            };

            CheckBoxVoipEnabled.IsChecked = AudioSettings.VoipEnabled;
            SliderVoipPlaybackVolume.Value = Math.Clamp(AudioSettings.VoipPlaybackVolume, 0f, 1f);
            SliderVoipCaptureVolume.Value = Math.Clamp(AudioSettings.VoipCaptureVolume, 0f, 1f);
            CheckBoxVoipPushToTalk.IsChecked = AudioSettings.VoipUsePushToTalk;
            CheckBoxVoipBoost.IsChecked = AudioSettings.VoipBoostEnabled;
        }
        catch
        {
            DisableAudioSettings();
        }
    }

    private void SaveAudioSettings()
    {
        if (!AudioSettingsAvailable || AudioSettingsService == null)
            return;

        AudioSettings.EffectsVolume = (float)SliderEffectsVolume.Value;
        AudioSettings.MusicVolume = (float)SliderMusicVolume.Value;
        AudioSettings.VoiceVolume = (float)SliderVoiceVolume.Value;
        AudioSettings.SoundQuality = ComboBoxSoundQuality.SelectedIndex switch
        {
            1 => "Medium",
            2 => "High",
            _ => "Low"
        };

        AudioSettings.VoipEnabled = CheckBoxVoipEnabled.IsChecked == true;
        AudioSettings.VoipPlaybackVolume = (float)SliderVoipPlaybackVolume.Value;
        AudioSettings.VoipCaptureVolume = (float)SliderVoipCaptureVolume.Value;
        AudioSettings.VoipUsePushToTalk = CheckBoxVoipPushToTalk.IsChecked == true;
        AudioSettings.VoipBoostEnabled = CheckBoxVoipBoost.IsChecked == true;

        if (JsonSerializer.Serialize(AudioSettings) != LoadedAudioSettings)
            ApplyLauncherSettings(null, AudioSettings);
    }

    private void UpdateVolumeText(TextBlock textBlock, double value)
    {
        textBlock.Text = $"{Math.Round(value * 100)}%";
    }

    private void SliderEffectsVolume_OnValueChanged(object? sender, Avalonia.Controls.Primitives.RangeBaseValueChangedEventArgs e)
        => UpdateVolumeText(TextBlockEffectsVolume, e.NewValue);

    private void SliderMusicVolume_OnValueChanged(object? sender, Avalonia.Controls.Primitives.RangeBaseValueChangedEventArgs e)
        => UpdateVolumeText(TextBlockMusicVolume, e.NewValue);

    private void SliderVoiceVolume_OnValueChanged(object? sender, Avalonia.Controls.Primitives.RangeBaseValueChangedEventArgs e)
        => UpdateVolumeText(TextBlockVoiceVolume, e.NewValue);

    private void SliderVoipPlaybackVolume_OnValueChanged(object? sender, Avalonia.Controls.Primitives.RangeBaseValueChangedEventArgs e)
        => UpdateVolumeText(TextBlockVoipPlaybackVolume, e.NewValue);

    private void SliderVoipCaptureVolume_OnValueChanged(object? sender, Avalonia.Controls.Primitives.RangeBaseValueChangedEventArgs e)
        => UpdateVolumeText(TextBlockVoipCaptureVolume, e.NewValue);
    private void LoadGameConfigSettings()
    {
        var registry = Game.GetRegistry();

        if (!Game.TryGetPath(out _) || !registry.HasSection(Game.Id))
        {
            DisableVideoSettings();
            DisableAudioSettings();
            return;
        }

        FpsLimit = registry.Get(Game.Id, "video.fpsLimit", 100);

        if (!FpsLimits.Contains(FpsLimit))
            FpsLimit = 100;

        ComboBoxFpsLimit.ItemsSource =
            FpsLimits.Select(x => $"{x} FPS").ToArray();

        ComboBoxFpsLimit.SelectedIndex =
            Array.IndexOf(FpsLimits, FpsLimit);

        VoiceHelpEnabled =
            registry.Get(Game.Id, "audio.voiceHelp", false);

        CheckBoxVoiceHelp.IsChecked = VoiceHelpEnabled;
    }

    private void SaveGameConfigSettings()
    {
        var registry = Game.GetRegistry();

        if (!Game.TryGetPath(out string? gamePath) ||
            string.IsNullOrWhiteSpace(gamePath) ||
            !registry.HasSection(Game.Id))
            return;

        if (ComboBoxFpsLimit.SelectedIndex >= 0)
        {
            FpsLimit = FpsLimits[ComboBoxFpsLimit.SelectedIndex];
            registry.Set(Game.Id, "video.fpsLimit", FpsLimit);

            SaveFpsLimitToGame(gamePath, FpsLimit);
        }

        VoiceHelpEnabled = CheckBoxVoiceHelp.IsChecked == true;
        registry.Set(Game.Id, "audio.voiceHelp", VoiceHelpEnabled);
    }
    private static void SaveFpsLimitToGame(string gamePath, int fps)
    {
        string configPath = Path.Combine(
            gamePath,
            "mods",
            "bf2142",
            "GameLogicInit.con");

        string directory = Path.GetDirectoryName(configPath)!;
        Directory.CreateDirectory(directory);

        var lines = File.Exists(configPath)
            ? File.ReadAllLines(configPath).ToList()
            : new List<string>();

        // Remove previous active game.lockfps commands.
        lines.RemoveAll(line =>
        {
            string trimmed = line.TrimStart();

            if (trimmed.StartsWith("rem ", StringComparison.OrdinalIgnoreCase))
                return false;

            string command = trimmed.Split(
                [' ', '\t'],
                StringSplitOptions.RemoveEmptyEntries
            ).FirstOrDefault() ?? "";

            return command.Equals(
                "game.lockfps",
                StringComparison.OrdinalIgnoreCase);
        });

        // Add the selected FPS limit.
        lines.Add($"game.lockfps {fps}");

        File.WriteAllLines(configPath, lines);

        Logger.Info($"FPS limit applied to GameLogicInit.con: {fps}");
    }
    private async void OpenLogs_Click(object? sender, RoutedEventArgs e)
    {
        try
        {
            Directory.CreateDirectory(LogDirectory);
            var topLevel = TopLevel.GetTopLevel(this);
            if (topLevel != null)
                await topLevel.Launcher.LaunchDirectoryInfoAsync(new DirectoryInfo(LogDirectory));
        }
        catch (Exception ex)
        {
            Logger.Error("Failed to open log directory", ex);
        }
    }
    private async void OpenDemos_Click(object? sender, RoutedEventArgs e)
    {
        try
        {
            Directory.CreateDirectory(DemoDirectory);

            Process.Start(new ProcessStartInfo
            {
                FileName = DemoDirectory,
                UseShellExecute = true
            });
        }
        catch (Exception ex)
        {
            Logger.Error($"Failed to open demos directory: {ex}");
        }
    }
    private void OnLanguageChanged(object? sender, EventArgs e)
    {
        Dispatcher.UIThread.Post(() =>
        {
            UpdateAllCheckBoxTexts();

            int antialiasingIndex = ComboBoxAntialiasing.SelectedIndex;
            int soundQualityIndex = ComboBoxSoundQuality.SelectedIndex;

            ComboBoxAntialiasing.ItemsSource =
                new[] { Locale.Get("Off"), "2x", "4x", "8x" };

            ComboBoxAntialiasing.SelectedIndex = antialiasingIndex;

            FillQualityComboBox(ComboBoxTerrain, VideoSettings.TerrainQuality);
            FillQualityComboBox(ComboBoxGeometry, VideoSettings.GeometryQuality);
            FillQualityComboBox(ComboBoxLighting, VideoSettings.LightingQuality);
            FillQualityComboBox(ComboBoxDynamicLighting, VideoSettings.DynamicLightingQuality, canBeOff: true);
            FillQualityComboBox(ComboBoxDynamicShadows, VideoSettings.DynamicShadowsQuality, canBeOff: true);
            FillQualityComboBox(ComboBoxEffects, VideoSettings.EffectsQuality);
            FillQualityComboBox(ComboBoxTextures, VideoSettings.TextureQuality);
            FillQualityComboBox(ComboBoxTextureFiltering, VideoSettings.TextureFilteringQuality);

            ComboBoxSoundQuality.ItemsSource = new[]
            {
            Locale.Get("Low"),
            Locale.Get("Medium"),
            Locale.Get("High")
        };

            ComboBoxSoundQuality.SelectedIndex = soundQualityIndex;
        });
    }
    private void ConfigureCheckBoxText(CheckBox checkBox)
    {
        checkBox.IsCheckedChanged += (_, _) =>
            UpdateCheckBoxText(checkBox);

        UpdateCheckBoxText(checkBox);
    }

    private void UpdateCheckBoxText(CheckBox checkBox)
    {
        checkBox.Content = Locale.Get(
            checkBox.IsChecked == true ? "Enabled" : "Disabled");
    }

    private void UpdateAllCheckBoxTexts()
    {
        foreach (var checkBox in new[]
        {
        CheckBoxBloom,
        CheckBoxVoiceHelp,
        CheckBoxVoipEnabled,
        CheckBoxVoipPushToTalk,
        CheckBoxVoipBoost
    })
        {
            UpdateCheckBoxText(checkBox);
        }
    }
    private async void ButtonSave_OnClick(object? sender, RoutedEventArgs e)
    {
        try
        {
            SaveLanguageSettings();
            if (!SaveGameLanguage())
                return;
            SaveVideoSettings();
            SaveAudioSettings();
            SaveGameConfigSettings();
            if (!await SaveGamePathAsync())
                return;

            if (DataContext is IDialogContext ctx)
                ctx.Close();
        }
        catch (Exception ex)
        {
            Logger.Error("Failed to save settings", ex);
        }
    }

    private void ButtonCancel_OnClick(object? sender, RoutedEventArgs e)
    {
        if (DataContext is IDialogContext ctx)
            ctx.Close();
    }

    private async void ButtonUninstall_OnClick(object? sender, RoutedEventArgs e)
    {
        if (TopLevel.GetTopLevel(this) is not Window owner)
            return;

        var cancel = new Button { Content = Locale.Get("UninstallGameCancel"), MinWidth = 90, IsCancel = true };
        var confirm = new Button
        {
            Content = Locale.Get("UninstallGameConfirmButton"),
            MinWidth = 90,
            Background = new SolidColorBrush(Color.Parse("#C62828")),
            Foreground = Brushes.White,
            IsDefault = true
        };

        var dialog = new Window
        {
            Title = Locale.Get("UninstallGameTitle"),
            Width = 400,
            SizeToContent = SizeToContent.Height,
            CanResize = false,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Content = new StackPanel
            {
                Margin = new Thickness(20),
                Spacing = 18,
                Children =
                {
                    new TextBlock
                    {
                        Text = Locale.Get("UninstallGameConfirm"),
                        TextWrapping = TextWrapping.Wrap
                    },
                    new StackPanel
                    {
                        Orientation = Avalonia.Layout.Orientation.Horizontal,
                        HorizontalAlignment = Avalonia.Layout.HorizontalAlignment.Right,
                        Spacing = 10,
                        Children = { cancel, confirm }
                    }
                }
            }
        };

        cancel.Click += (_, _) => dialog.Close(false);
        confirm.Click += (_, _) => dialog.Close(true);

        if (!await dialog.ShowDialog<bool>(owner))
            return;

        try
        {
            await Game.UninstallAsync();
            if (DataContext is IDialogContext ctx)
                ctx.Close();
        }
        catch (Exception ex)
        {
            var ok = new Button
            {
                Content = Locale.Get("CommonOk"),
                HorizontalAlignment = Avalonia.Layout.HorizontalAlignment.Right
            };

            var error = new Window
            {
                Title = Locale.Get("UninstallGameError"),
                Width = 400,
                Height = 160,
                WindowStartupLocation = WindowStartupLocation.CenterOwner,
                Content = new StackPanel
                {
                    Margin = new Thickness(20),
                    Spacing = 15,
                    Children =
                    {
                        new TextBlock { Text = ex.Message, TextWrapping = TextWrapping.Wrap },
                        ok
                    }
                }
            };

            ok.Click += (_, _) => error.Close();
            await error.ShowDialog(owner);
        }
    }
}

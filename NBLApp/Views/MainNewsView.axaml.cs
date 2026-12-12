using Avalonia;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Media;
using Avalonia.Media.Imaging;
using Avalonia.Threading;
using NBL;
using NBL.Services;
using NBLApp.Controls;
using NBLApp.Localization;
using NBLNet;
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Data;
using System.Drawing.Printing;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using TheArtOfDev.HtmlRenderer.Avalonia;

namespace NBLApp.Views;

public partial class MainNewsView : View
{
    private readonly List<News> _news = new();
    private News? _selectedNews;

    private bool _loadStarted;

    private static readonly HttpClient ImageHttpClient = new()
    {
        Timeout = TimeSpan.FromSeconds(15)
    };

    private static readonly ConcurrentDictionary<string, Bitmap>
        ImageCache = new(StringComparer.OrdinalIgnoreCase);

    public MainNewsView()
    {
        InitializeComponent();
    }

    public MainNewsView(
        Launcher launcher,
        ViewPresenter<Launcher> presenter,
        object? arg)
        : base(launcher, presenter, arg)
    {
        InitializeComponent();

        Loaded += async (_, _) =>
        {
            if (_loadStarted)
                return;

            _loadStarted = true;
            await LoadNewsAsync();
        };
    }

    private static string GetLanguageCode()
    {
        return Locale.CurrentCulture.TwoLetterISOLanguageName == "ru"
            ? "ru"
            : "en";
    }

    private async Task LoadNewsAsync()
    {
        string language = GetLanguageCode();
        string cacheFile = $"news-{language}.json";

        ConnectionState.Text = "Подключение к серверу...";
        EmptyState.Text = "Загрузка новостей...";
        EmptyState.IsVisible = true;

        try
        {
            News[] news = await Launcher.Server.GetNews(
    limit: 50,
    offset: 0,
    langCode: language);

            _news.Clear();
            _news.AddRange(news);

            ConnectionState.Text = "Онлайн";

            try
            {
                await ApiCacheService.SaveAsync(cacheFile, _news);
            }
            catch (Exception cacheException)
            {
                Logger.Warning($"Failed to save news cache: {cacheException.Message}");
            }

            Logger.Info($"News loaded from API: {news.Length}, language={language}");
        }
        catch (Exception ex)
        {
            Logger.Warning($"Failed to load news from API: {ex.Message}");

            try
            {
                List<News>? cached =
                    await ApiCacheService.LoadAsync<List<News>>(cacheFile);

                if (cached != null)
                {
                    _news.Clear();
                    _news.AddRange(cached);

                    ConnectionState.Text = "Офлайн · кэш";
                    Logger.Info($"News loaded from cache: {_news.Count}");
                }
                else
                {
                    ConnectionState.Text = "Нет соединения";
                }
            }
            catch (Exception cacheException)
            {
                Logger.Error("Failed to load cached news.", cacheException);
                ConnectionState.Text = "Нет соединения";
            }
        }

        ApplySearch();

        if (_news.Count > 0)
        {
            ShowNews(_news[0]);
        }
        else
        {
            ClearDetails();
        }
    }

    private void ApplySearch()
    {
        string query = SearchBox.Text?.Trim() ?? "";

        var filtered = _news.Where(news =>
            news.Title.Contains(query, StringComparison.OrdinalIgnoreCase) ||
            news.Text.Contains(query, StringComparison.OrdinalIgnoreCase) ||
            news.Author.Contains(query, StringComparison.OrdinalIgnoreCase)
        ).ToList();

        NewsList.Children.Clear();

        foreach (News news in filtered)
            NewsList.Children.Add(CreateNewsCard(news));

        EmptyState.Text = _news.Count == 0
            ? "Новости недоступны"
            : "Новости не найдены";

        EmptyState.IsVisible = filtered.Count == 0;
    }
    private static string BuildNewsHtml(string? content)
    {
        content ??= string.Empty;

        return "<html><head><style>" +
               "body { color: #D5DCE4; font-family: Arial; font-size: 15px; margin: 0; padding: 0; }" +
               "p { margin-top: 0; margin-bottom: 12px; }" +
               "a { color: #70B7FF; }" +
               "img { max-width: 100%; }" +
               "</style></head><body>" +
               content +
               "</body></html>";
    }
    private static string GetPlainText(string? html)
    {
        if (string.IsNullOrWhiteSpace(html))
            return string.Empty;

        html = Regex.Replace(
            html,
            @"<(script|style)\b[^>]*>.*?</\1>",
            " ",
            RegexOptions.IgnoreCase | RegexOptions.Singleline);

        html = Regex.Replace(
            html,
            @"<\s*(br|/p|/div|/li|/h[1-6])\b[^>]*>",
            " ",
            RegexOptions.IgnoreCase);

        html = Regex.Replace(html, @"<[^>]+>", " ");

        html = WebUtility.HtmlDecode(html);

        return Regex.Replace(html, @"\s+", " ").Trim();
    }
    private Border CreateNewsCard(News news)
    {

        var fallback = new TextBlock
        {
            Text = "NETBAT2142",
            Foreground = Brushes.White,
            FontSize = 17,
            FontWeight = FontWeight.Bold,
            TextWrapping = TextWrapping.Wrap,
            HorizontalAlignment = Avalonia.Layout.HorizontalAlignment.Center,
            VerticalAlignment = Avalonia.Layout.VerticalAlignment.Center,
            TextAlignment = TextAlignment.Center,
            Margin = new Thickness(8)
        };

        var imageControl = new Image
        {
            Stretch = Stretch.UniformToFill,
            IsVisible = false
        };

        var imageGrid = new Grid();
        imageGrid.Children.Add(fallback);
        imageGrid.Children.Add(imageControl);

        var image = new Border
        {
            Width = 165,
            Height = 105,
            Background = Brush.Parse("#25445C"),
            CornerRadius = new CornerRadius(4),
            Child = imageGrid
        };

        _ = LoadImageAsync(news.Image, imageControl, fallback);

        string description = GetPlainText(news.Text);

        if (description.Length > 145)
            description = description[..145] + "...";

        var text = new StackPanel
        {
            Spacing = 6,
            VerticalAlignment = Avalonia.Layout.VerticalAlignment.Center
        };

        text.Children.Add(new TextBlock
        {
            Text = news.Title,
            FontSize = 16,
            FontWeight = FontWeight.Bold,
            TextWrapping = TextWrapping.Wrap
        });

        text.Children.Add(new TextBlock
        {
            Text = description,
            FontSize = 12,
            Opacity = 0.7,
            TextWrapping = TextWrapping.Wrap,
            MaxHeight = 42
        });

        text.Children.Add(new TextBlock
        {
            Text = $"{GetAuthor(news)}  ·  {GetDate(news)}",
            FontSize = 10,
            Opacity = 0.55,
            TextWrapping = TextWrapping.Wrap
        });

        var content = new Grid
        {
            ColumnDefinitions = new ColumnDefinitions("165,*"),
            ColumnSpacing = 14
        };

        content.Children.Add(image);

        Grid.SetColumn(text, 1);
        content.Children.Add(text);

        var card = new Border
        {
            Padding = new Thickness(10),
            Background = Brush.Parse(
                _selectedNews == news ? "#554A4A4A" : "#33000000"),
            BorderBrush = Brush.Parse(
                _selectedNews == news ? "#AAFFFFFF" : "#33FFFFFF"),
            BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(5),
            Child = content,
            Cursor = new Cursor(StandardCursorType.Hand)
        };

        card.PointerPressed += (_, _) => ShowNews(news);

        card.PointerEntered += (_, _) =>
        {
            card.Background = Brush.Parse("#554A4A4A");
        };

        card.PointerExited += (_, _) =>
        {
            card.Background = Brush.Parse(
                _selectedNews == news ? "#554A4A4A" : "#33000000");
        };

        return card;
    }

    private void ShowNews(News news)
    {
        _selectedNews = news;

        DetailTitle.Text = news.Title;
        DetailMeta.Text = $"{GetAuthor(news)}  ·  {GetDate(news)}";
        DetailCategory.Text = "Новости";
        DetailContent.Content = new HtmlPanel
        {
            Text = BuildNewsHtml(news.Text)
        };

        DetailImage.Background = Brush.Parse("#25445C");

        DetailImageControl.Source = null;
        DetailImageControl.IsVisible = false;
        DetailImageText.IsVisible = true;
        DetailImageText.Text = "NETBAT2142";

        _ = LoadImageAsync(
            news.Image,
            DetailImageControl,
            DetailImageText,
            news.Id);

        ApplySearch();
    }

    private void ClearDetails()
    {
        DetailTitle.Text = "Новости недоступны";
        DetailMeta.Text = "";
        DetailCategory.Text = "Новости";
        DetailContent.Content = new HtmlPanel
        {
            Text = BuildNewsHtml("Не удалось получить публикации с сервера.")
        };

        DetailImageControl.Source = null;
        DetailImageControl.IsVisible = false;
        DetailImageText.IsVisible = true;
    }

    private static string GetAuthor(News news)
    {
        return string.IsNullOrWhiteSpace(news.Author)
            ? "NetBat Team"
            : news.Author;
    }

    private static string GetDate(News news)
    {
        return news.CreatedAt == default
            ? ""
            : news.CreatedAt.ToLocalTime()
                .ToString("dd.MM.yyyy", Locale.CurrentCulture);
    }

    private string ResolveImageUrl(string imagePath)
    {
        if (Uri.TryCreate(
                imagePath,
                UriKind.Absolute,
                out Uri? absoluteUri) &&
            (absoluteUri.Scheme == Uri.UriSchemeHttp ||
             absoluteUri.Scheme == Uri.UriSchemeHttps))
        {
            return absoluteUri.AbsoluteUri;
        }

        var serverUri = new Uri(
            Launcher.Server.ServerAddress.TrimEnd('/') + "/");

        return new Uri(
            serverUri,
            imagePath.TrimStart('/')).AbsoluteUri;
    }

    private async Task LoadImageAsync(
        string? imagePath,
        Image target,
        TextBlock fallback,
        string? newsId = null)
    {
        if (string.IsNullOrWhiteSpace(imagePath))
            return;

        try
        {
            string url = ResolveImageUrl(imagePath);

            if (!ImageCache.TryGetValue(url, out Bitmap? bitmap))
            {
                using var response = await ImageHttpClient.GetAsync(url);
                response.EnsureSuccessStatusCode();

                using var stream =
                    await response.Content.ReadAsStreamAsync();

                using var memory = new MemoryStream();

                await stream.CopyToAsync(memory);
                memory.Position = 0;

                var downloaded = new Bitmap(memory);

                bitmap = ImageCache.GetOrAdd(url, downloaded);

                if (!ReferenceEquals(bitmap, downloaded))
                    downloaded.Dispose();
            }

            await Dispatcher.UIThread.InvokeAsync(() =>
            {
                if (newsId != null &&
                    _selectedNews?.Id != newsId)
                    return;

                target.Source = bitmap;
                target.IsVisible = true;
                fallback.IsVisible = false;
            });
        }
        catch (Exception ex)
        {
            Logger.Warning(
                $"Failed to load news image '{imagePath}': {ex.Message}");
        }
    }

    private void SearchBox_OnTextChanged(
        object? sender,
        TextChangedEventArgs e)
    {
        ApplySearch();
    }
}

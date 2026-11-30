using Avalonia;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Media;
using NBL;
using NBLApp.Controls;
using NBLApp.Localization;
using System;
using System.Collections.Generic;
using System.Linq;

namespace NBLApp.Views;

public partial class MainNewsView : View
{
    private readonly List<NewsItem> _news = new();
    private NewsItem? _selectedNews;

    public MainNewsView()
    {
        InitializeComponent();
        InitializeNews();
    }

    public MainNewsView(
        Launcher launcher,
        ViewPresenter<Launcher> presenter,
        object? arg)
        : base(launcher, presenter, arg)
    {
        InitializeComponent();
        InitializeNews();
    }

    private void InitializeNews()
    {
        _news.AddRange(new[]
        {
            new NewsItem(
                "Обновление NetBat2142 Launcher 0.7.5",
                "Продолжаем улучшать лаунчер и исправлять обнаруженные ошибки.",
                "NetBat Team",
                "Обновления",
                "29.11.2026",
                "#25445C",
                "LAUNCHER 0.7.5",
                @"Вышло обновление NetBat2142 Launcher.

В этой версии продолжается работа над совместимостью, стабильностью и удобством использования.

Мы внимательно изучаем сообщения игроков и постепенно исправляем обнаруженные проблемы."
            ),

            new NewsItem(
                "Состояние серверов Battlefield 2142",
                "Новости о доступности игровых серверов и работе платформ.",
                "NetBat Team",
                "Проект",
                "27.11.2026",
                "#493A25",
                "SERVERS",
                @"Мы продолжаем следить за состоянием игровых серверов.

Наша цель — обеспечить игрокам стабильное подключение и удобный доступ к различным игровым платформам."
            ),

            new NewsItem(
                "Новости сообщества NetBat2142",
                "Обсуждения, события и жизнь нашего сообщества.",
                "Community",
                "Сообщество",
                "24.11.2026",
                "#49302F",
                "COMMUNITY",
                @"Сообщество NetBat2142 продолжает развиваться.

Следите за новостями, делитесь впечатлениями и приглашайте друзей возвращаться на поля сражений Battlefield 2142."
            ),

            new NewsItem(
                "История Battlefield 2142",
                "Вспоминаем путь игры от релиза до наших дней.",
                "NetBat Team",
                "История",
                "20.11.2026",
                "#34452D",
                "BATTLEFIELD 2142",
                @"Battlefield 2142 — игра, которая оставила заметный след в истории серии.

От первых сражений между PAC и EU до современных проектов сообщества — история игры продолжается благодаря её поклонникам."
            ),

            new NewsItem(
                "Планы дальнейшего развития проекта",
                "Что мы хотим улучшить и добавить в NetBat2142.",
                "NetBat Team",
                "Разработка",
                "15.11.2026",
                "#3D3450",
                "ROADMAP",
                @"Работа над NetBat2142 продолжается.

В планах — улучшение лаунчера, новые возможности, развитие инфраструктуры и дальнейшая поддержка сообщества."
            )
        });

        ApplySearch();

        if (_news.Count > 0)
            ShowNews(_news[0]);
    }

    private void ApplySearch()
    {
        string query = SearchBox.Text?.Trim() ?? "";

        var filtered = _news.Where(news =>
            news.Title.Contains(query, StringComparison.OrdinalIgnoreCase) ||
            news.Description.Contains(query, StringComparison.OrdinalIgnoreCase) ||
            news.Category.Contains(query, StringComparison.OrdinalIgnoreCase) ||
            news.Author.Contains(query, StringComparison.OrdinalIgnoreCase)
        ).ToList();

        NewsList.Children.Clear();

        foreach (var news in filtered)
            NewsList.Children.Add(CreateNewsCard(news));

        EmptyState.IsVisible = filtered.Count == 0;
    }

    private Border CreateNewsCard(NewsItem news)
    {
        var image = new Border
        {
            Width = 165,
            Height = 105,
            Background = Brush.Parse(news.Color),
            CornerRadius = new CornerRadius(4),
            Child = new TextBlock
            {
                Text = news.ImageText,
                Foreground = Brushes.White,
                FontSize = 17,
                FontWeight = FontWeight.Bold,
                TextWrapping = TextWrapping.Wrap,
                HorizontalAlignment = Avalonia.Layout.HorizontalAlignment.Center,
                VerticalAlignment = Avalonia.Layout.VerticalAlignment.Center,
                TextAlignment = TextAlignment.Center
            }
        };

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
            Text = news.Description,
            FontSize = 12,
            Opacity = 0.7,
            TextWrapping = TextWrapping.Wrap,
            MaxHeight = 42
        });

        text.Children.Add(new TextBlock
        {
            Text = $"{news.Author}  ·  {news.Category}  ·  {news.Date}",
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
            Padding = new Avalonia.Thickness(10),
            Background = Brush.Parse(
                _selectedNews == news ? "#554A4A4A" : "#33000000"),
            BorderBrush = Brush.Parse(
                _selectedNews == news ? "#AAFFFFFF" : "#33FFFFFF"),
            BorderThickness = new Avalonia.Thickness(1),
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

    private void ShowNews(NewsItem news)
    {
        _selectedNews = news;

        DetailTitle.Text = news.Title;
        DetailMeta.Text = $"{news.Author}  ·  {news.Date}";
        DetailCategory.Text = news.Category;
        DetailContent.Text = news.Content;

        DetailImage.Background = Brush.Parse(news.Color);
        DetailImageText.Text = news.ImageText;

        ApplySearch();
    }

    private void SearchBox_OnTextChanged(
        object? sender,
        TextChangedEventArgs e)
    {
        ApplySearch();
    }

    private record NewsItem(
        string Title,
        string Description,
        string Author,
        string Category,
        string Date,
        string Color,
        string ImageText,
        string Content
    );
}

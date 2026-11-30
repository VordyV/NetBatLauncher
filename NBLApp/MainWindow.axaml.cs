using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.Notifications;
using Avalonia.Interactivity;
using NBL;
using NBLApp.Controls;
using NBLApp.Localization;
using NBLApp.Views;
using System;
using System.Threading.Tasks;
using Window = Avalonia.Controls.Window;
using WindowNotificationManager = Ursa.Controls.WindowNotificationManager;

namespace NBLApp;

public partial class MainWindow : Window
{
    protected Launcher Launcher;
    protected ViewPresenter<Launcher> ViewPresenter;
    protected WindowNotificationManager NotificationManager;
    private const double BaseWidth = 1600;
    private const double BaseHeight = 900;
    public string LauncherTitle => Locale.Get("LauncherTitle");
    public MainWindow()
    {
        InitializeComponent();
    }

    public MainWindow(Launcher launcher)
    {

        this.Loaded += async (_, _) => await Safe.RunAsync(this.OnLoaded, nameof(OnLoaded));

        this.Launcher = launcher;

        this.ViewPresenter = new ViewPresenter<Launcher>(this.Launcher, views: new()
        {
            {"main", (l, vp, arg) => new MainView(l, vp, arg)},
        });

        InitializeComponent();
        this.DataContext = this;

        this.NotificationManager = new WindowNotificationManager(this);
        this.NotificationManager.Position = NotificationPosition.BottomRight;

        Notify.Init(this.NotificationManager);

        this.MainContent.Content = this.ViewPresenter.Content;
        this.ViewPresenter.LoadView("main", this.Launcher.GetGames()[0]);

        this.PropertyChanged += (_, e) =>
        {
            if (e.Property == WindowStateProperty)
            {
                if (WindowState == WindowState.Maximized)
                    WindowChrome.SetMaximizedState();
                else
                    WindowChrome.SetMinimizedState();
            }
        };
        WindowChrome.SetMinimizedState();

    }
    private void Locale_LanguageChanged(object? sender, EventArgs e)
    {
        this.DataContext = null;
        this.DataContext = this;
    }

    private Task OnLoaded()
    {
        var screen = Screens.ScreenFromWindow(this);

        if (screen != null)
        {
            var area = screen.WorkingArea;
            double scale = screen.Scaling;

            Width = Math.Min(1640, area.Width / scale);
            Height = Math.Min(940, area.Height / scale);

            int windowWidth = (int)Math.Round(Width * scale);
            int windowHeight = (int)Math.Round(Height * scale);

            int x = area.X + (area.Width - windowWidth) / 2;
            int y = area.Y + (area.Height - windowHeight) / 2;

            Position = new PixelPoint(x, y);
        }

        return Task.CompletedTask;
    }
    private void Window_OnClickHide(object? sender, RoutedEventArgs e)
    {
        this.WindowState = WindowState.Minimized;
    }

    private void Window_OnClickMinMax(object? sender, RoutedEventArgs e)
    {
        if (this.WindowState != WindowState.Maximized)
        {
            this.WindowState = WindowState.Maximized;
        }
        else
        {
            this.WindowState = WindowState.Normal;
        }

    }


    private double CalculateScale(double width, double height)
    {
        return Math.Min(
            width / BaseWidth,
            height / BaseHeight
        );
    }
    private void Window_OnClickClose(object? sender, RoutedEventArgs e)
    {
        this.Close();
    }
}
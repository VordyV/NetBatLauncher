using System;
using System.Threading.Tasks;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Interactivity;
using Avalonia.Markup.Xaml;
using Irihi.Avalonia.Shared.Contracts;
using NBL;
using NBLApp.Localization;

namespace NBLApp.Forms;

public partial class Disclaimer : UserControl
{
    protected Game Game;
    protected Launcher Launcher;
    
    public Disclaimer()
    {
        InitializeComponent();
    }
    
    public Disclaimer(Launcher launcher, Game game)
    {
        Game = game;
        Launcher = launcher;
        InitializeComponent();
        Loaded += async (sender, args) => await OnLoaded(sender, args);
    }

    private async Task OnLoaded(object? sender, RoutedEventArgs e)
    {
        try
        {
            string? text = await this.Launcher.Server.GetGameDisclaimer(this.Game.Id, langCode: Locale.CurrentCulture.TwoLetterISOLanguageName);
            this.HtmlPanelText.Text = $"<html><head><style>body {{color:white; margin: 0px; padding: 0px;}} p {{margin: 0px; padding: 0px;}}</style></head><body>{text}</body></html>";
        }
        catch (Exception exception)
        {
            this.HtmlPanelText.Text = "Failed to retrieve the text :(";
        }
    }

    private void Button_OnClick(object? sender, RoutedEventArgs e)
    {
        if (DataContext is IDialogContext ctx) ctx.Close();
    }
}
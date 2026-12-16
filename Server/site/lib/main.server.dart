library;
import 'package:jaspr/dom.dart';
import 'package:jaspr/server.dart';
import 'app.dart';
import 'main.server.options.dart';

void main() {
  Jaspr.initializeApp(
    options: defaultServerOptions,
  );

  runApp(Document(
    title: 'site',
    head: [
      link(rel: "stylesheet", href: "https://cdn.jsdelivr.net/npm/daisyui@5"),
      script(src: "https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4")
    ],
    body: App(),
  ));
}

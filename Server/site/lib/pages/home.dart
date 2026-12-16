import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

@client
class Home extends StatefulComponent {
  const Home({super.key});

  @override
  State<Home> createState() => HomeState();
}

class HomeState extends State<Home> {

  @override
  void initState() {
    super.initState();
  }

  @override
  Component build(BuildContext context) {
    return section([
      div([Component.text("Announcement of the new site, nothing to show yet")], classes: "grid place-content-center border-t border-base-300 h-80")
    ]);
  }
}

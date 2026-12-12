import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'data/app_state.dart';
import 'data/local_db.dart';
import 'screens/home_screen.dart';
import 'screens/login_screen.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final state = AppState(await LocalDb.open(), await SharedPreferences.getInstance());
  await state.init();
  runApp(ChangeNotifierProvider.value(value: state, child: const FieldPulseApp()));
}

class FieldPulseApp extends StatelessWidget {
  const FieldPulseApp({super.key});

  @override
  Widget build(BuildContext context) {
    final loggedIn = context.select<AppState, bool>((s) => s.loggedIn);
    return MaterialApp(
      title: 'FieldPulse',
      theme: ThemeData(colorSchemeSeed: const Color(0xFF00796B), useMaterial3: true),
      home: loggedIn ? const HomeScreen() : const LoginScreen(),
    );
  }
}

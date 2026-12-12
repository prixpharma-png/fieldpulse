import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../data/api.dart';
import '../data/app_state.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});
  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _user = TextEditingController();
  final _pass = TextEditingController();
  late final _server = TextEditingController(text: context.read<AppState>().server);
  bool _busy = false;
  String? _error;

  Future<void> _login() async {
    setState(() { _busy = true; _error = null; });
    try {
      await context.read<AppState>().login(_server.text.trim(), _user.text, _pass.text);
    } on ApiException catch (e) {
      setState(() => _error = e.offline ? 'No connection to the server. Login needs internet once.' : e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: ListView(padding: const EdgeInsets.all(24), children: [
          const SizedBox(height: 40),
          Text('FieldPulse', style: Theme.of(context).textTheme.headlineMedium, textAlign: TextAlign.center),
          const SizedBox(height: 32),
          TextField(controller: _user, decoration: const InputDecoration(labelText: 'Username'),
              autocorrect: false, textInputAction: TextInputAction.next),
          TextField(controller: _pass, decoration: const InputDecoration(labelText: 'Password'),
              obscureText: true, onSubmitted: (_) => _login()),
          ExpansionTile(title: const Text('Server'), tilePadding: EdgeInsets.zero, children: [
            TextField(controller: _server, decoration: const InputDecoration(labelText: 'Server address')),
          ]),
          if (_error != null) Padding(padding: const EdgeInsets.only(top: 12),
              child: Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
          const SizedBox(height: 24),
          FilledButton(onPressed: _busy ? null : _login,
              child: _busy ? const SizedBox(height: 20, width: 20, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Text('Log in')),
        ]),
      ),
    );
  }
}

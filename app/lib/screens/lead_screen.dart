import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../data/app_state.dart';

class LeadScreen extends StatefulWidget {
  const LeadScreen({super.key});
  @override
  State<LeadScreen> createState() => _LeadScreenState();
}

class _LeadScreenState extends State<LeadScreen> {
  final _clientId = uuid.v4();
  final _f = <String, TextEditingController>{
    for (final k in ['contact_person', 'business_name', 'mobile', 'city', 'province', 'notes'])
      k: TextEditingController()
  };
  bool _saved = false;

  static const _labels = {'contact_person': 'Contact person *', 'business_name': 'Clinic / farm / pharmacy name',
    'mobile': 'Mobile', 'city': 'City', 'province': 'Province', 'notes': 'Notes'};

  Future<void> _save() async {
    if (_f['contact_person']!.text.trim().isEmpty) return;
    _saved = true;
    await context.read<AppState>().save('lead', _clientId, {
      for (final e in _f.entries) if (e.value.text.trim().isNotEmpty) e.key: e.value.text.trim(),
      'created_on_phone': DateTime.now().toUtc().toIso8601String(),
    });
    if (mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('New lead')),
    body: ListView(padding: const EdgeInsets.all(16), children: [
      for (final e in _f.entries) TextField(controller: e.value, maxLines: e.key == 'notes' ? 3 : 1,
          keyboardType: e.key == 'mobile' ? TextInputType.phone : null,
          decoration: InputDecoration(labelText: _labels[e.key])),
      const SizedBox(height: 16),
      FilledButton(onPressed: _saved ? null : _save, child: const Text('Save lead')),
    ]),
  );
}

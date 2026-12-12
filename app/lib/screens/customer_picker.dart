import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../data/app_state.dart';

/// Searchable list of the rep's customers (from the phone's copy).
Future<Map<String, Object?>?> pickCustomer(BuildContext context) async {
  final all = await context.read<AppState>().db.customers();
  if (!context.mounted) return null;
  return showModalBottomSheet<Map<String, Object?>>(
    context: context, isScrollControlled: true,
    builder: (_) => _Picker(all: all),
  );
}

class _Picker extends StatefulWidget {
  const _Picker({required this.all});
  final List<Map<String, Object?>> all;
  @override
  State<_Picker> createState() => _PickerState();
}

class _PickerState extends State<_Picker> {
  String q = '';
  @override
  Widget build(BuildContext context) {
    final list = widget.all.where((c) => (c['name'] as String).toLowerCase().contains(q.toLowerCase())).toList();
    return SafeArea(child: SizedBox(height: MediaQuery.of(context).size.height * .8, child: Column(children: [
      Padding(padding: const EdgeInsets.all(12), child: TextField(autofocus: true,
          decoration: const InputDecoration(prefixIcon: Icon(Icons.search), hintText: 'Search customer'),
          onChanged: (v) => setState(() => q = v))),
      if (widget.all.isEmpty) const Padding(padding: EdgeInsets.all(24),
          child: Text('No customers on this phone yet. Sync when you have signal.')),
      Expanded(child: ListView.builder(itemCount: list.length, itemBuilder: (_, i) => ListTile(
          title: Text(list[i]['name'] as String),
          subtitle: Text('${list[i]['customer_group'] ?? ''} - ${list[i]['territory'] ?? ''}'),
          onTap: () => Navigator.pop(context, list[i])))),
    ])));
  }
}

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../data/app_state.dart';
import '../data/location.dart';
import 'customer_picker.dart';
import 'order_screen.dart';

const purposes = ['Detailing', 'Order booking', 'Follow-up', 'Collection', 'Complaint', 'Farm visit'];

/// One visit: check in at the customer (GPS), record the discussion, check out (GPS).
class VisitScreen extends StatefulWidget {
  const VisitScreen({super.key});
  @override
  State<VisitScreen> createState() => _VisitScreenState();
}

class _VisitScreenState extends State<VisitScreen> {
  final _clientId = uuid.v4();
  Map<String, Object?>? _customer;
  Fix? _inFix;
  DateTime? _inAt;
  String _purpose = purposes.first;
  final _discussion = TextEditingController();
  final _next = TextEditingController();
  final Set<String> _products = {};
  List<Map<String, Object?>> _items = [];
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    context.read<AppState>().db.items().then((i) => setState(() => _items = i));
  }

  Map<String, dynamic> _payload() => {
    'customer_id': _customer?['erp_id'],
    'check_in_at': _inAt!.toUtc().toIso8601String(),
    'check_in_lat': _inFix?.lat, 'check_in_lng': _inFix?.lng,
    'purpose': _purpose, 'discussion': _discussion.text, 'products_detailed': _products.toList(),
    'next_action': _next.text,
  };

  Future<void> _checkIn() async {
    setState(() => _busy = true);
    try {
      _inFix = await currentFix();
      _inAt = DateTime.now();
      if (!mounted) return;
      await context.read<AppState>().save('visit', _clientId, _payload());
    } catch (e) {
      _snack(e.toString().replaceFirst('Exception: ', ''));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _checkOut() async {
    if (_discussion.text.trim().isEmpty) return _snack('Write what you discussed.');
    setState(() => _busy = true);
    Fix? out;
    try { out = await currentFix(); } catch (_) {} // check-out still saves without GPS
    if (!mounted) return;
    await context.read<AppState>().save('visit', _clientId, {
      ..._payload(),
      'check_out_at': DateTime.now().toUtc().toIso8601String(),
      'check_out_lat': out?.lat, 'check_out_lng': out?.lng,
    });
    if (mounted) Navigator.pop(context);
  }

  void _snack(String m) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));

  @override
  Widget build(BuildContext context) {
    final started = _inAt != null;
    return Scaffold(
      appBar: AppBar(title: const Text('Visit')),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        Card(child: ListTile(
          leading: const Icon(Icons.storefront),
          title: Text(_customer?['name'] as String? ?? 'Choose customer'),
          subtitle: _customer == null ? null : Text('${_customer!['customer_group'] ?? ''}'),
          trailing: started ? null : const Icon(Icons.edit),
          onTap: started ? null : () async {
            final c = await pickCustomer(context);
            if (c != null) setState(() => _customer = c);
          },
        )),
        if (!started) FilledButton.icon(onPressed: _customer != null && !_busy ? _checkIn : null,
            icon: const Icon(Icons.login), label: const Text('Check in here (GPS)')),
        if (started) ...[
          Text('Checked in ${TimeOfDay.fromDateTime(_inAt!).format(context)}'
              '${_inFix != null ? ' (±${_inFix!.accuracy.round()} m)' : ''}'),
          const SizedBox(height: 12),
          DropdownButtonFormField(initialValue: _purpose, decoration: const InputDecoration(labelText: 'Purpose'),
              items: [for (final p in purposes) DropdownMenuItem(value: p, child: Text(p))],
              onChanged: (v) => setState(() => _purpose = v!)),
          TextField(controller: _discussion, maxLines: 4,
              decoration: const InputDecoration(labelText: 'Discussion')),
          const SizedBox(height: 12),
          const Text('Products detailed'),
          Wrap(spacing: 6, children: [
            for (final i in _items) FilterChip(
              label: Text(i['item_name'] as String), selected: _products.contains(i['item_code']),
              onSelected: (on) => setState(() => on ? _products.add(i['item_code'] as String)
                  : _products.remove(i['item_code'])))
          ]),
          TextField(controller: _next, decoration: const InputDecoration(labelText: 'Next action')),
          const SizedBox(height: 16),
          OutlinedButton.icon(icon: const Icon(Icons.shopping_cart), label: const Text('Take an order'),
              onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) =>
                  OrderScreen(customer: _customer, visitClientId: _clientId)))),
          const SizedBox(height: 8),
          FilledButton.icon(onPressed: _busy ? null : _checkOut, icon: const Icon(Icons.logout),
              label: const Text('Check out and save')),
        ],
      ]),
    );
  }
}

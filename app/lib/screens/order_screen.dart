import 'package:intl/intl.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../data/app_state.dart';
import 'customer_picker.dart';

final money = NumberFormat.currency(locale: 'en_PK', symbol: 'Rs ', decimalDigits: 0);

class _Line {
  _Line(this.item, this.rate);
  final Map<String, Object?> item;
  final double? rate;
  double qty = 1;
}

/// Order: pick customer and items, save offline with a client ID.
/// Prices shown are a guide; ERPNext sets the final rate from its price list.
class OrderScreen extends StatefulWidget {
  const OrderScreen({super.key, this.customer, this.visitClientId});
  final Map<String, Object?>? customer;
  final String? visitClientId;
  @override
  State<OrderScreen> createState() => _OrderScreenState();
}

class _OrderScreenState extends State<OrderScreen> {
  final _clientId = uuid.v4(); // made once: saving twice can never make two orders
  late Map<String, Object?>? _customer = widget.customer;
  final List<_Line> _lines = [];
  final _notes = TextEditingController();
  bool _saved = false;

  double get _total => _lines.fold(0, (t, l) => t + (l.rate ?? 0) * l.qty);

  Future<void> _addItem() async {
    final db = context.read<AppState>().db;
    final items = await db.items();
    if (!mounted) return;
    final picked = await showModalBottomSheet<Map<String, Object?>>(context: context, isScrollControlled: true,
        builder: (_) => SafeArea(child: SizedBox(height: MediaQuery.of(context).size.height * .8,
            child: ListView(children: [
              for (final i in items.where((i) => !_lines.any((l) => l.item['item_code'] == i['item_code'])))
                ListTile(title: Text(i['item_name'] as String), subtitle: Text(i['item_code'] as String),
                    onTap: () => Navigator.pop(context, i)),
            ]))));
    if (picked == null) return;
    final rate = await db.price(picked['item_code'] as String, _customer?['price_list'] as String?);
    setState(() => _lines.add(_Line(picked, rate)));
  }

  Future<void> _save() async {
    if (_saved) return;
    _saved = true;
    await context.read<AppState>().save('order', _clientId, {
      'customer_id': _customer!['erp_id'],
      'visit_client_id': widget.visitClientId,
      'notes': _notes.text,
      'created_on_phone': DateTime.now().toUtc().toIso8601String(),
      'lines': [for (final l in _lines) {'item_code': l.item['item_code'], 'qty': l.qty}],
      // kept for the phone's order list only; the server ignores unknown fields
      'customer_name': _customer!['name'],
      'estimate': _total,
    });
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Order saved. It goes to ERPNext as a draft.')));
      Navigator.pop(context);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('New order')),
      floatingActionButton: _customer == null ? null
          : FloatingActionButton.extended(onPressed: _addItem, icon: const Icon(Icons.add), label: const Text('Add item')),
      body: ListView(padding: const EdgeInsets.fromLTRB(16, 16, 16, 96), children: [
        Card(child: ListTile(
          leading: const Icon(Icons.storefront),
          title: Text(_customer?['name'] as String? ?? 'Choose customer'),
          trailing: widget.customer == null ? const Icon(Icons.edit) : null,
          onTap: widget.customer != null ? null : () async {
            final c = await pickCustomer(context);
            if (c != null) setState(() => _customer = c);
          },
        )),
        for (final l in _lines) Card(child: Padding(padding: const EdgeInsets.all(8), child: Row(children: [
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(l.item['item_name'] as String, style: const TextStyle(fontWeight: FontWeight.w600)),
            Text(l.rate == null ? 'No price on phone' : '${money.format(l.rate)} x ${l.qty.toStringAsFixed(0)} = '
                '${money.format(l.rate! * l.qty)}'),
          ])),
          IconButton(icon: const Icon(Icons.remove), onPressed: () => setState(() {
            if (l.qty > 1) { l.qty--; } else { _lines.remove(l); }
          })),
          Text(l.qty.toStringAsFixed(0), style: Theme.of(context).textTheme.titleMedium),
          IconButton(icon: const Icon(Icons.add), onPressed: () => setState(() => l.qty++)),
        ]))),
        if (_lines.isNotEmpty) ...[
          ListTile(title: const Text('Estimated total'), trailing: Text(money.format(_total),
              style: Theme.of(context).textTheme.titleLarge)),
          const Text('Final price and tax are set by the office in ERPNext.', style: TextStyle(fontSize: 12)),
          TextField(controller: _notes, decoration: const InputDecoration(labelText: 'Notes for the office')),
          const SizedBox(height: 16),
          FilledButton(onPressed: _customer != null && !_saved ? _save : null, child: const Text('Save order')),
        ],
      ]),
    );
  }
}

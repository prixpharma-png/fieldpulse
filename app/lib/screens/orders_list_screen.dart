import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../data/app_state.dart';
import 'order_screen.dart';

class OrdersListScreen extends StatefulWidget {
  const OrdersListScreen({super.key});
  @override
  State<OrdersListScreen> createState() => _OrdersListScreenState();
}

class _OrdersListScreenState extends State<OrdersListScreen> {
  List<Map<String, Object?>> _rows = [];

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final r = await context.read<AppState>().db.byKind('order');
    if (mounted) setState(() => _rows = r);
  }

  @override
  Widget build(BuildContext context) {
    final s = context.read<AppState>();
    return Scaffold(
      appBar: AppBar(title: const Text('My orders')),
      body: RefreshIndicator(
        onRefresh: () async { await s.runSync(); await _load(); },
        child: _rows.isEmpty ? ListView(children: const [Padding(padding: EdgeInsets.all(32),
            child: Text('No orders yet.', textAlign: TextAlign.center))])
            : ListView.builder(itemCount: _rows.length, itemBuilder: (_, i) {
          final r = _rows[i];
          final p = jsonDecode(r['payload'] as String) as Map<String, dynamic>;
          final resp = r['response'] == null ? null : jsonDecode(r['response'] as String) as Map<String, dynamic>;
          final erpName = resp?['erp_name'] as String?;
          final String status;
          final Color color;
          if (r['status'] == 'failed') {
            status = 'Rejected: ${r['last_error']}'; color = Colors.red;
          } else if (r['status'] == 'pending') {
            status = 'Waiting for signal'; color = Colors.orange;
          } else if (erpName == null) {
            status = 'Received, sending to ERPNext'; color = Colors.blue;
          } else {
            status = '$erpName - ${resp?['erp_status'] ?? 'Draft'}'; color = Colors.green;
          }
          final total = (resp?['erp_grand_total'] ?? p['estimate']) as num?;
          return ListTile(
            leading: Icon(Icons.circle, color: color, size: 14),
            title: Text(p['customer_name'] as String? ?? p['customer_id'] as String),
            subtitle: Text(status),
            trailing: total == null ? null : Text(money.format(total)),
          );
        }),
      ),
    );
  }
}

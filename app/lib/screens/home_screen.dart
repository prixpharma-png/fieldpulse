import 'package:intl/intl.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../data/app_state.dart';
import 'attendance_screen.dart';
import 'lead_screen.dart';
import 'order_screen.dart';
import 'orders_list_screen.dart';
import 'visit_screen.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});
  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  List<Map<String, dynamic>> _today = [];

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final t = await context.read<AppState>().db.attendanceToday();
    if (mounted) setState(() => _today = t);
  }

  Future<void> _open(Widget screen) async {
    await Navigator.push(context, MaterialPageRoute(builder: (_) => screen));
    _load();
  }

  @override
  Widget build(BuildContext context) {
    final s = context.watch<AppState>();
    final checkedIn = _today.any((a) => a['kind'] == 'in');
    final checkedOut = _today.any((a) => a['kind'] == 'out');
    String time(String kind) => DateFormat.jm()
        .format(DateTime.parse(_today.firstWhere((a) => a['kind'] == kind)['taken_at'] as String).toLocal());

    return Scaffold(
      appBar: AppBar(title: Text('Hi, ${s.user?['full_name'] ?? ''}'), actions: [
        IconButton(
          tooltip: 'Sync now',
          onPressed: s.syncing ? null : () async { await s.runSync(); _load(); },
          icon: s.syncing ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
              : Badge(isLabelVisible: s.pending > 0, label: Text('${s.pending}'), child: const Icon(Icons.sync)),
        ),
        PopupMenuButton(itemBuilder: (_) => [
          PopupMenuItem(onTap: () async {
            try { await s.logout(); } on StateError catch (e) {
              if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
            }
          }, child: const Text('Log out')),
        ]),
      ]),
      body: RefreshIndicator(
        onRefresh: () async { await s.runSync(); await _load(); },
        child: ListView(padding: const EdgeInsets.all(16), children: [
          Card(child: ListTile(
            leading: Icon(checkedIn ? Icons.check_circle : Icons.access_time,
                color: checkedIn ? Colors.green : null, size: 36),
            title: Text(!checkedIn ? 'Not checked in today'
                : checkedOut ? 'Day closed (in ${time('in')}, out ${time('out')})' : 'Checked in at ${time('in')}'),
            subtitle: s.lastSyncMessage != null ? Text(s.lastSyncMessage!) : null,
            trailing: checkedOut ? null : FilledButton(
              onPressed: () => _open(AttendanceScreen(kind: checkedIn ? 'out' : 'in')),
              child: Text(checkedIn ? 'Check out' : 'Check in')),
          )),
          const SizedBox(height: 8),
          _tile(Icons.storefront, 'New visit', 'Check in at a customer, record the discussion',
              checkedIn ? () => _open(const VisitScreen()) : null),
          _tile(Icons.shopping_cart, 'New order', 'Draft order, sent to ERPNext',
              checkedIn ? () => _open(const OrderScreen()) : null),
          _tile(Icons.person_add, 'New lead', 'A new vet, farm or pharmacy', () => _open(const LeadScreen())),
          _tile(Icons.receipt_long, 'My orders', 'Status from ERPNext', () => _open(const OrdersListScreen())),
          if (!checkedIn) const Padding(padding: EdgeInsets.all(8),
              child: Text('Check in first to start visits and orders.', textAlign: TextAlign.center)),
        ]),
      ),
    );
  }

  Widget _tile(IconData icon, String title, String sub, VoidCallback? onTap) => Card(
      child: ListTile(leading: Icon(icon), title: Text(title), subtitle: Text(sub), onTap: onTap,
          enabled: onTap != null, trailing: const Icon(Icons.chevron_right)));
}

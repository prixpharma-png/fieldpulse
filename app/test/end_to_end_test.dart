// Full flow against the REAL backend + local ERPNext copy.
// Run: FP_API=http://localhost:8000 FP_USER=ali FP_PASS=alipass123 flutter test test/end_to_end_test.dart
import 'dart:convert';
import 'dart:io';

import 'package:fieldpulse/data/api.dart';
import 'package:fieldpulse/data/local_db.dart';
import 'package:fieldpulse/data/sync_service.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:uuid/uuid.dart';

void main() {
  final url = Platform.environment['FP_API'];
  sqfliteFfiInit();

  test('offline day in the field, then sync: one draft Sales Order in ERPNext', () async {
    final db = await LocalDb.open(factory: databaseFactoryFfi, path: inMemoryDatabasePath);
    final api = Api(baseUrl: url!);
    final sync = SyncService(api, db);
    await api.login(Platform.environment['FP_USER']!, Platform.environment['FP_PASS']!, 'e2e-phone');
    await sync.syncAll();
    final customers = await db.customers();
    expect(customers.length, greaterThanOrEqualTo(9));
    final farm = customers.firstWhere((c) => c['name'] == 'Al-Noor Poultry Farm');
    expect(await db.price('YP-001', farm['price_list'] as String?), 1850);

    // --- airplane mode ---
    api.baseUrl = 'http://127.0.0.1:9'; // nothing listens here
    const u = Uuid();
    final jpeg = base64Encode([0xFF, 0xD8, 0xFF, 0xE0, ...List.filled(500, 0)]);
    final now = DateTime.now().toUtc().toIso8601String();
    final attId = u.v4(), visitId = u.v4(), orderId = u.v4(), leadId = u.v4();
    await db.enqueue('attendance', attId, {'client_id': attId, 'kind': 'in', 'taken_at': now, 'lat': 31.5,
      'lng': 74.3, 'selfie_base64': jpeg});
    await db.enqueue('visit', visitId, {'client_id': visitId, 'customer_id': farm['erp_id'], 'check_in_at': now,
      'discussion': 'Detailed AD3E', 'products_detailed': ['YP-001']});
    await db.enqueue('order', orderId, {'client_id': orderId, 'customer_id': farm['erp_id'], 'visit_client_id': visitId,
      'lines': [{'item_code': 'YP-001', 'qty': 10}, {'item_code': 'YP-003', 'qty': 4}]});
    await db.enqueue('lead', leadId, {'client_id': leadId, 'contact_person': 'Dr Bilal', 'business_name': 'Bilal Pet Clinic',
      'city': 'Lahore'});
    final off = await sync.syncAll();
    expect(off.error, isNotNull);
    expect(await db.pendingCount(), 4);

    // --- back online: sync 3 times ---
    api.baseUrl = url;
    for (var i = 0; i < 3; i++) { await sync.syncAll(); }
    expect(await db.pendingCount(), 0);

    await Future.delayed(const Duration(seconds: 2)); // backend pushes to ERPNext in the background
    final orders = await api.get('/orders') as List;
    final mine = orders.where((o) => o['client_id'] == orderId).toList();
    expect(mine.length, 1);
    expect(mine.first['erp_name'], isNotNull);
    expect(mine.first['erp_status'], 'Draft');
    expect(mine.first['erp_grand_total'], 10 * 1850 + 4 * 3400);
    final leads = await api.get('/leads') as List;
    expect(leads.firstWhere((l) => l['client_id'] == leadId)['erp_name'], isNotNull);
    // ignore: avoid_print
    print('ERPNext order ${mine.first['erp_name']} total ${mine.first['erp_grand_total']}');
  }, skip: url == null ? 'set FP_API to run against a real backend' : false);
}

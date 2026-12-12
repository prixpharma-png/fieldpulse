import 'dart:convert';

import 'package:fieldpulse/data/api.dart';
import 'package:fieldpulse/data/local_db.dart';
import 'package:fieldpulse/data/sync_service.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

/// Fake backend that behaves like the real one: same client_id => same record.
class FakeServer {
  final orders = <String, Map<String, dynamic>>{};
  bool offline = false;
  bool loseNextReply = false;
  int posts = 0;

  Future<http.Response> handle(http.Request r) async {
    if (offline) throw http.ClientException('no network');
    if (r.method == 'POST') {
      posts++;
      final b = jsonDecode(r.body) as Map<String, dynamic>;
      orders.putIfAbsent(b['client_id'] as String, () => {...b, 'erp_name': 'SAL-ORD-${orders.length + 1}'});
      if (loseNextReply) { loseNextReply = false; throw http.ClientException('connection reset'); }
      return http.Response(jsonEncode(orders[b['client_id']]), 200);
    }
    if (r.url.path == '/masters') {
      return http.Response(jsonEncode({'server_time': '2026-12-12T00:00:00Z', 'customers': [], 'items': [], 'prices': []}), 200);
    }
    return http.Response(jsonEncode(orders.values.toList()), 200);
  }
}

void main() {
  sqfliteFfiInit();
  late LocalDb db;
  late FakeServer server;
  late SyncService sync;

  setUp(() async {
    db = await LocalDb.open(factory: databaseFactoryFfi, path: inMemoryDatabasePath);
    server = FakeServer();
    sync = SyncService(Api(baseUrl: 'http://x', client: MockClient(server.handle))..accessToken = 't', db);
  });

  test('order saved offline uploads later, once', () async {
    server.offline = true;
    await db.enqueue('order', 'ord-1', {'client_id': 'ord-1', 'customer_id': 'C1', 'lines': []});
    final r1 = await sync.syncAll();
    expect(r1.error, isNotNull);
    expect(await db.pendingCount(), 1);

    server.offline = false;
    for (var i = 0; i < 3; i++) { await sync.syncAll(); }
    expect(await db.pendingCount(), 0);
    expect(server.orders.length, 1);
    expect(server.posts, 1); // sent rows are never sent again
  });

  test('reply lost mid-upload: retried with the same id, still one order', () async {
    await db.enqueue('order', 'ord-2', {'client_id': 'ord-2', 'customer_id': 'C1', 'lines': []});
    server.loseNextReply = true;
    await sync.syncAll();
    expect(await db.pendingCount(), 1);
    await sync.syncAll();
    expect(await db.pendingCount(), 0);
    expect(server.orders.length, 1);
    expect(server.posts, 2);
  });

  test('saving the same record twice keeps one outbox row', () async {
    await db.enqueue('visit', 'v-1', {'client_id': 'v-1', 'check_in_at': 'x'});
    await db.enqueue('visit', 'v-1', {'client_id': 'v-1', 'check_in_at': 'x', 'check_out_at': 'y'});
    final rows = await db.byKind('visit');
    expect(rows.length, 1);
    expect(jsonDecode(rows.first['payload'] as String)['check_out_at'], 'y');
  });
}

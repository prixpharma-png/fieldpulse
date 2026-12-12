import 'dart:convert';

import 'package:path/path.dart' as p;
import 'package:sqflite/sqflite.dart';

/// Offline store on the phone. Everything the rep does is saved here first,
/// then the outbox is uploaded when there is a network.
class LocalDb {
  LocalDb(this.db);
  final Database db;

  static Future<LocalDb> open({DatabaseFactory? factory, String? path}) async {
    final f = factory ?? databaseFactory;
    final dbPath = path ?? p.join(await f.getDatabasesPath(), 'fieldpulse.db');
    final db = await f.openDatabase(dbPath,
        options: OpenDatabaseOptions(version: 1, onCreate: (db, _) async {
          final b = db.batch();
          b.execute('CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT)');
          b.execute('CREATE TABLE customers (erp_id TEXT PRIMARY KEY, name TEXT, customer_group TEXT, '
              'territory TEXT, price_list TEXT, mobile TEXT, active INTEGER)');
          b.execute('CREATE TABLE items (item_code TEXT PRIMARY KEY, item_name TEXT, item_group TEXT, '
              'stock_uom TEXT, active INTEGER)');
          b.execute('CREATE TABLE prices (erp_id TEXT PRIMARY KEY, item_code TEXT, price_list TEXT, rate REAL, uom TEXT)');
          // kind: attendance | visit | lead | order.  status: pending | sent | failed
          b.execute('CREATE TABLE outbox (client_id TEXT PRIMARY KEY, kind TEXT, payload TEXT, status TEXT, '
              'attempts INTEGER DEFAULT 0, last_error TEXT, response TEXT, created_at TEXT, updated_at TEXT)');
          await b.commit(noResult: true);
        }));
    return LocalDb(db);
  }

  Future<String?> getMeta(String k) async {
    final r = await db.query('meta', where: 'k = ?', whereArgs: [k]);
    return r.isEmpty ? null : r.first['v'] as String?;
  }

  Future<void> setMeta(String k, String? v) =>
      db.insert('meta', {'k': k, 'v': v}, conflictAlgorithm: ConflictAlgorithm.replace);

  // ---------- master data ----------
  Future<void> saveMasters(Map<String, dynamic> m) async {
    final b = db.batch();
    for (final c in m['customers'] as List) {
      b.insert('customers', {
        'erp_id': c['erp_id'], 'name': c['name'], 'customer_group': c['customer_group'],
        'territory': c['territory'], 'price_list': c['price_list'], 'mobile': c['mobile'],
        'active': c['active'] == true ? 1 : 0,
      }, conflictAlgorithm: ConflictAlgorithm.replace);
    }
    for (final i in m['items'] as List) {
      b.insert('items', {
        'item_code': i['item_code'], 'item_name': i['item_name'], 'item_group': i['item_group'],
        'stock_uom': i['stock_uom'], 'active': i['active'] == true ? 1 : 0,
      }, conflictAlgorithm: ConflictAlgorithm.replace);
    }
    for (final pr in m['prices'] as List) {
      b.insert('prices', {
        'erp_id': pr['erp_id'], 'item_code': pr['item_code'], 'price_list': pr['price_list'],
        'rate': (pr['rate'] as num).toDouble(), 'uom': pr['uom'],
      }, conflictAlgorithm: ConflictAlgorithm.replace);
    }
    await b.commit(noResult: true);
    await setMeta('masters_since', m['server_time'] as String?);
  }

  Future<List<Map<String, Object?>>> customers() =>
      db.query('customers', where: 'active = 1', orderBy: 'name');

  Future<List<Map<String, Object?>>> items() => db.query('items', where: 'active = 1', orderBy: 'item_name');

  Future<double?> price(String itemCode, String? priceList) async {
    final r = await db.query('prices',
        where: 'item_code = ? AND price_list = ?', whereArgs: [itemCode, priceList ?? 'Standard Selling'], limit: 1);
    return r.isEmpty ? null : (r.first['rate'] as num).toDouble();
  }

  // ---------- outbox ----------
  /// Save once per client_id. Saving the same id again only updates the payload while it is still pending.
  Future<void> enqueue(String kind, String clientId, Map<String, dynamic> payload) async {
    final now = DateTime.now().toUtc().toIso8601String();
    final existing = await db.query('outbox', where: 'client_id = ?', whereArgs: [clientId]);
    if (existing.isEmpty) {
      await db.insert('outbox', {
        'client_id': clientId, 'kind': kind, 'payload': jsonEncode(payload), 'status': 'pending',
        'created_at': now, 'updated_at': now,
      });
    } else {
      // e.g. a visit gets its check-out later: upload again (server updates the same visit)
      await db.update('outbox', {'payload': jsonEncode(payload), 'status': 'pending', 'updated_at': now},
          where: 'client_id = ?', whereArgs: [clientId]);
    }
  }

  Future<List<Map<String, Object?>>> pending() =>
      db.query('outbox', where: "status = 'pending'", orderBy: 'created_at');

  Future<List<Map<String, Object?>>> byKind(String kind) =>
      db.query('outbox', where: 'kind = ?', whereArgs: [kind], orderBy: 'created_at DESC');

  Future<int> pendingCount() async =>
      Sqflite.firstIntValue(await db.rawQuery("SELECT COUNT(*) FROM outbox WHERE status = 'pending'")) ?? 0;

  Future<void> markSent(String clientId, Map<String, dynamic> response) => db.update(
      'outbox', {'status': 'sent', 'response': jsonEncode(response), 'last_error': null,
        'updated_at': DateTime.now().toUtc().toIso8601String()},
      where: 'client_id = ?', whereArgs: [clientId]);

  Future<void> markError(String clientId, String error, {required bool permanent}) => db.rawUpdate(
      'UPDATE outbox SET attempts = attempts + 1, last_error = ?, status = ?, updated_at = ? WHERE client_id = ?',
      [error, permanent ? 'failed' : 'pending', DateTime.now().toUtc().toIso8601String(), clientId]);

  Future<void> saveResponse(String clientId, Map<String, dynamic> response) => db.update(
      'outbox', {'response': jsonEncode(response)}, where: 'client_id = ?', whereArgs: [clientId]);

  /// Today's attendance (in / out) recorded on this phone, sent or not.
  Future<List<Map<String, dynamic>>> attendanceToday() async {
    final today = DateTime.now();
    return (await byKind('attendance'))
        .map((r) => {...jsonDecode(r['payload'] as String) as Map<String, dynamic>, 'status': r['status']})
        .where((a) {
      final t = DateTime.parse(a['taken_at'] as String).toLocal();
      return t.year == today.year && t.month == today.month && t.day == today.day;
    }).toList();
  }

  Future<void> clearAll() async {
    for (final t in ['meta', 'customers', 'items', 'prices', 'outbox']) {
      await db.delete(t);
    }
  }
}

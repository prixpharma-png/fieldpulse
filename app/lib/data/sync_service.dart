import 'dart:convert';

import 'api.dart';
import 'local_db.dart';

const _endpoints = {'attendance': '/attendance', 'visit': '/visits', 'lead': '/leads', 'order': '/orders'};

class SyncResult {
  int sent = 0, failed = 0, waiting = 0;
  String? error;
  @override
  String toString() => 'sent $sent, waiting $waiting, failed $failed${error != null ? ' ($error)' : ''}';
}

/// Uploads the outbox and downloads master data. Safe to run any number of times:
/// every record carries its client_id, so the server never makes duplicates.
class SyncService {
  SyncService(this.api, this.db);
  final Api api;
  final LocalDb db;
  bool _running = false;

  Future<SyncResult> syncAll() async {
    final res = SyncResult();
    if (_running) return res..error = 'already running';
    _running = true;
    try {
      await pushOutbox(res);
      if (res.error == null) {
        await pullMasters();
        await refreshOrders();
      }
    } on ApiException catch (e) {
      res.error = e.toString();
    } finally {
      _running = false;
    }
    return res;
  }

  Future<void> pushOutbox(SyncResult res) async {
    for (final row in await db.pending()) {
      final id = row['client_id'] as String;
      try {
        final out = await api.post(_endpoints[row['kind']]!, _decode(row['payload'] as String));
        await db.markSent(id, out as Map<String, dynamic>);
        res.sent++;
      } on ApiException catch (e) {
        await db.markError(id, e.toString(), permanent: e.permanent);
        if (e.permanent) {
          res.failed++;
        } else {
          res.waiting++;
          if (e.offline) {
            res.error = e.toString();
            return; // no network: stop, try again later
          }
        }
      }
    }
  }

  Future<void> pullMasters() async {
    final since = await db.getMeta('masters_since');
    final m = await api.get('/masters', since == null ? null : {'since': since}) as Map<String, dynamic>;
    await db.saveMasters(m);
  }

  /// Order status from ERPNext (Draft, To Deliver and Bill, ...).
  Future<void> refreshOrders() async {
    for (final o in await api.get('/orders') as List) {
      await db.saveResponse(o['client_id'] as String, o as Map<String, dynamic>);
    }
  }
}

Map<String, dynamic> _decode(String s) => Map<String, dynamic>.from(jsonDecode(s) as Map);

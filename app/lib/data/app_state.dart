import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:uuid/uuid.dart';

import 'api.dart';
import 'local_db.dart';
import 'sync_service.dart';

const uuid = Uuid();

/// App-wide state: who is logged in, the local database, and sync.
class AppState extends ChangeNotifier {
  AppState(this.db, this.prefs, {FlutterSecureStorage? secure})
      : secure = secure ?? const FlutterSecureStorage();

  final LocalDb db;
  final SharedPreferences prefs;
  final FlutterSecureStorage secure;
  late Api api;
  late SyncService sync;
  Map<String, dynamic>? user;
  int pending = 0;
  bool syncing = false;
  String? lastSyncMessage;

  // Default for the Android emulator talking to a backend on the same PC.
  static const defaultServer = 'http://10.0.2.2:8000';
  String get server => prefs.getString('server') ?? defaultServer;

  String get deviceId {
    var id = prefs.getString('device_id');
    if (id == null) {
      id = uuid.v4();
      prefs.setString('device_id', id);
    }
    return id;
  }

  Future<void> init() async {
    api = Api(baseUrl: server, onTokens: (a, r) async {
      await secure.write(key: 'access', value: a);
      await secure.write(key: 'refresh', value: r);
    });
    sync = SyncService(api, db);
    api.accessToken = await secure.read(key: 'access');
    api.refreshToken = await secure.read(key: 'refresh');
    final name = prefs.getString('user_name');
    if (api.refreshToken != null && name != null) {
      user = {'full_name': name, 'username': prefs.getString('username')};
    }
    pending = await db.pendingCount();
  }

  bool get loggedIn => user != null;

  Future<void> login(String server, String username, String password) async {
    await prefs.setString('server', server);
    api.baseUrl = server;
    final u = await api.login(username.trim(), password, deviceId);
    if (prefs.getString('username') != u['username']) {
      await db.clearAll(); // different rep on this phone: start clean
    }
    user = u;
    await prefs.setString('user_name', u['full_name'] as String);
    await prefs.setString('username', u['username'] as String);
    notifyListeners();
    await runSync();
  }

  Future<void> logout() async {
    final p = await db.pendingCount();
    if (p > 0) throw StateError('$p records not uploaded yet. Sync first.');
    await secure.deleteAll();
    api.accessToken = api.refreshToken = null;
    user = null;
    notifyListeners();
  }

  /// Save to the phone first; upload straight away if there is a network.
  Future<void> save(String kind, String clientId, Map<String, dynamic> payload) async {
    await db.enqueue(kind, clientId, {...payload, 'client_id': clientId});
    pending = await db.pendingCount();
    notifyListeners();
    runSync(); // fire and forget; stays in the outbox if offline
  }

  Future<void> runSync() async {
    if (syncing) return;
    syncing = true;
    notifyListeners();
    final r = await sync.syncAll();
    syncing = false;
    pending = await db.pendingCount();
    lastSyncMessage = r.error != null ? 'Offline: saved on phone ($pending waiting)' : 'Synced: ${r.sent} sent';
    notifyListeners();
  }
}

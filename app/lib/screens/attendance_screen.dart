import 'dart:convert';
import 'dart:io';

import 'package:image_picker/image_picker.dart';
import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../data/app_state.dart';
import '../data/location.dart';

/// Check in / check out: selfie + GPS + time. Works with no internet.
class AttendanceScreen extends StatefulWidget {
  const AttendanceScreen({super.key, required this.kind});
  final String kind; // in | out
  @override
  State<AttendanceScreen> createState() => _AttendanceScreenState();
}

class _AttendanceScreenState extends State<AttendanceScreen> {
  XFile? _photo;
  Fix? _fix;
  String? _error;
  bool _busy = false;
  final _clientId = uuid.v4(); // fixed for this screen, so a double tap saves once

  @override
  void initState() {
    super.initState();
    _locate();
  }

  Future<void> _locate() async {
    try {
      final f = await currentFix();
      if (mounted) setState(() => _fix = f);
    } catch (e) {
      if (mounted) setState(() => _error = e.toString().replaceFirst('Exception: ', ''));
    }
  }

  Future<void> _selfie() async {
    // Small JPEG (~100-200 KB) so it uploads on a weak signal.
    final x = await ImagePicker().pickImage(source: ImageSource.camera, preferredCameraDevice: CameraDevice.front,
        maxWidth: 720, maxHeight: 720, imageQuality: 60);
    if (x != null) setState(() => _photo = x);
  }

  Future<void> _save() async {
    if (_photo == null || _fix == null) return;
    setState(() => _busy = true);
    final bytes = await _photo!.readAsBytes();
    if (!mounted) return;
    await context.read<AppState>().save('attendance', _clientId, {
      'kind': widget.kind,
      'taken_at': DateTime.now().toUtc().toIso8601String(),
      'lat': _fix!.lat, 'lng': _fix!.lng, 'accuracy_m': _fix!.accuracy, 'mock_location': _fix!.mocked,
      'selfie_base64': base64Encode(bytes),
    });
    if (mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(widget.kind == 'in' ? 'Check in' : 'Check out')),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        AspectRatio(aspectRatio: 1, child: InkWell(onTap: _selfie, child: Card(clipBehavior: Clip.antiAlias,
            child: _photo == null
                ? const Center(child: Column(mainAxisSize: MainAxisSize.min,
                    children: [Icon(Icons.camera_front, size: 64), Text('Tap to take a selfie')]))
                : Image.file(File(_photo!.path), fit: BoxFit.cover)))),
        const SizedBox(height: 12),
        ListTile(
          leading: Icon(_fix == null ? Icons.gps_not_fixed : Icons.gps_fixed),
          title: Text(_fix == null ? (_error ?? 'Finding your location...')
              : '${_fix!.lat.toStringAsFixed(5)}, ${_fix!.lng.toStringAsFixed(5)}'),
          subtitle: _fix == null ? null : Text('Accuracy ${_fix!.accuracy.round()} m'
              '${_fix!.mocked ? ' - FAKE GPS DETECTED, this will be flagged' : ''}'),
          trailing: _error != null ? TextButton(onPressed: () { setState(() => _error = null); _locate(); },
              child: const Text('Retry')) : null,
        ),
        const SizedBox(height: 12),
        FilledButton(onPressed: _photo != null && _fix != null && !_busy ? _save : null,
            child: Text(widget.kind == 'in' ? 'Mark check in' : 'Mark check out')),
        const Padding(padding: EdgeInsets.only(top: 8),
            child: Text('Saved on the phone first. It uploads when you have signal.', textAlign: TextAlign.center)),
      ]),
    );
  }
}
